"""Minimal CoinGecko onchain client (stdlib only).

With LONGTAIL_CG_KEY the Pro onchain API is used (pro-api.coingecko.com/api/v3/onchain, header x-cg-pro-api-key);
the bot's main key COINGECKO_API_KEY is used only with LONGTAIL_USE_MAIN_KEY=1. COINGECKO_DEMO=1 switches to the demo
host. Without a key the public GeckoTerminal API (same JSON) is used, slowly.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PUBLIC = "https://api.geckoterminal.com/api/v2"
PRO = "https://pro-api.coingecko.com/api/v3/onchain"
DEMO = "https://api.coingecko.com/api/v3/onchain"
UA = "longtail-survival/0.1"


class Gecko:
    def __init__(self, key=None, demo=None, min_gap=None, opener=None):
        # LONGTAIL_CG_KEY is the hackathon key. The bot's own paid key (COINGECKO_API_KEY) is used only with
        # LONGTAIL_USE_MAIN_KEY=1, so this tracker never eats the budget of the live jobs on Render.
        if key is None:
            key = os.environ.get("LONGTAIL_CG_KEY") or (
                os.environ.get("COINGECKO_API_KEY", "") if os.environ.get("LONGTAIL_USE_MAIN_KEY") == "1" else "")
        self.key = key.strip()
        self.on_call = None   # budget hook: called with the path of every request sent
        self.demo = (demo if demo is not None else os.environ.get("COINGECKO_DEMO") == "1")
        if self.key:
            self.base = DEMO if self.demo else PRO
            self.header = "x-cg-demo-api-key" if self.demo else "x-cg-pro-api-key"
        else:
            self.base, self.header = PUBLIC, None
        # Analyst plan: 500 calls/min; public GeckoTerminal: ~30/min
        self.min_gap = min_gap if min_gap is not None else (0.15 if self.key and not self.demo else 2.2)
        self.calls = 0
        self._last = 0.0
        self._open = opener or urllib.request.urlopen

    @property
    def pro(self):
        return bool(self.key) and not self.demo

    def get(self, path, **params):
        params = {k: v for k, v in params.items() if v is not None}
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"accept": "application/json", "user-agent": UA}
        if self.header:
            headers[self.header] = self.key
        for attempt in range(5):
            wait = self.min_gap - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            if self.on_call:
                self.on_call(path)
            try:
                with self._open(urllib.request.Request(url, headers=headers), timeout=30) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if e.code == 408 and attempt >= 1:   # a query CoinGecko cannot answer in time: do not burn 5 tries
                    raise
                if e.code in (408, 429) or e.code >= 500:
                    time.sleep(min(60, 5 * (attempt + 1)))
                    continue
                if e.code == 404:
                    return {"data": []}
                raise
            except (urllib.error.URLError, TimeoutError):
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("CoinGecko unreachable: " + path)

    # --- endpoints -------------------------------------------------------------------------------------------------
    def graduations(self, dex="pumpswap", pages=3, created_hour_min=None, created_hour_max=None):
        """Newest pools on one Solana DEX. Pro: megafilter sorted by creation (also returns dead pools, so a past
        window can be backfilled without survivorship bias). Public: /new_pools filtered locally."""
        out = []
        for page in range(1, pages + 1):
            if self.pro:
                d = self.get("/pools/megafilter", networks="solana", dexes=dex, sort="pool_created_at_desc",
                             page=page, include="base_token,quote_token,dex",
                             pool_created_hour_min=created_hour_min, pool_created_hour_max=created_hour_max)
            else:
                d = self.get("/networks/solana/new_pools", page=page, include="base_token,quote_token,dex")
            rows = d.get("data") or []
            out += [p for p in rows if _rel(p, "dex") == dex]
            if not rows:
                break
        return out

    def pools(self, addresses):
        """Current state of up to 30 pools per call (/networks/solana/pools/multi)."""
        out = []
        for i in range(0, len(addresses), 30):
            chunk = addresses[i:i + 30]
            d = self.get("/networks/solana/pools/multi/" + ",".join(chunk))
            out += d.get("data") or []
        return out

    def top_holders(self, token):
        """Pro only: top holders of a token (share of supply per holder)."""
        if not self.pro:
            return None
        d = self.get(f"/networks/solana/tokens/{token}/top_holders")
        return ((d.get("data") or {}).get("attributes") or {}).get("holders")

    def token_info(self, token):
        """A token's info (1 call): its `attributes` dict, which carries `developer_address` (the address that
        launched it; null when CoinGecko does not know it). None when CoinGecko has no such token (404: the answer
        has no data object). An answer with a data object but no attributes gives {}."""
        d = self.get(f"/networks/solana/tokens/{token}/info")
        data = d.get("data") if isinstance(d, dict) else None
        if not isinstance(data, dict):
            return None
        a = data.get("attributes")
        return a if isinstance(a, dict) else {}


def _rel(pool, name):
    rid = (((pool.get("relationships") or {}).get(name) or {}).get("data") or {}).get("id", "")
    return rid if name == "dex" else rid.removeprefix("solana_")


def snapshot(pool):
    """Flatten one pool JSON into the numbers we store."""
    a = pool.get("attributes") or {}
    f = lambda v: float(v) if v not in (None, "") else None  # noqa: E731
    tx = (a.get("transactions") or {}).get("h24") or {}
    tx1 = (a.get("transactions") or {}).get("h1") or {}
    vol = a.get("volume_usd") or {}
    return {
        "pool": a.get("address"),
        "token": _rel(pool, "base_token"),
        "quote": _rel(pool, "quote_token"),
        "dex": _rel(pool, "dex"),
        "name": a.get("name"),
        "created": a.get("pool_created_at"),
        "price": f(a.get("base_token_price_usd")),
        "fdv": f(a.get("fdv_usd")),
        "liq": f(a.get("reserve_in_usd")),
        "vol_h1": f(vol.get("h1")),
        "vol_h24": f(vol.get("h24")),
        "tx_h1": (tx1.get("buys") or 0) + (tx1.get("sells") or 0),
        "tx_h24": (tx.get("buys") or 0) + (tx.get("sells") or 0),
    }


def ohlcv_hour(gecko, pool, limit=200, before=None):
    """Hourly candles [ts, o, h, l, c, v] oldest first, priced in USD for the base token."""
    d = gecko.get(f"/networks/solana/pools/{pool}/ohlcv/hour", aggregate=1, limit=limit, currency="usd",
                  token="base", before_timestamp=before)
    rows = (((d.get("data") or {}) if isinstance(d.get("data"), dict) else {}).get("attributes") or {}).get(
        "ohlcv_list") or []
    return sorted(rows)


# --- Analyst endpoints used by the deeper jobs (longtail/deep.py, longtail/wallets.py) ---------------------------------
def key_usage(gecko):
    """{'monthly_call_credit', 'current_remaining_monthly_calls', ...} from /key (one call)."""
    url_base = gecko.base.rsplit("/onchain", 1)[0]
    saved = gecko.base
    try:
        gecko.base = url_base
        return gecko.get("/key")
    finally:
        gecko.base = saved


def ohlcv(gecko, pool, tf="minute", aggregate=1, limit=1000, before=None):
    d = gecko.get(f"/networks/solana/pools/{pool}/ohlcv/{tf}", aggregate=aggregate, limit=limit, currency="usd",
                  token="base", before_timestamp=before)
    data = d.get("data") if isinstance(d.get("data"), dict) else {}
    return sorted((data.get("attributes") or {}).get("ohlcv_list") or [])


def trades(gecko, path, until_ts=None, max_pages=10, period="1d", min_usd=None):
    """Trades newest first, paged with the cursor, until a trade older than until_ts or max_pages.
    path: '/networks/solana/pools/<pool>/trades' or '/networks/solana/tokens/<mint>/trades'.
    Returns (rows, complete) where complete means the window back to until_ts was reached (or history ended)."""
    out, cursor = [], None
    for _ in range(max_pages):
        d = gecko.get(path, trading_period=period, per_page=300, cursor=cursor,
                      trade_volume_in_usd_greater_than=min_usd)
        rows = d.get("data") or []
        for r in rows:
            a = r.get("attributes") or {}
            out.append(a)
        cursor = (d.get("meta") or {}).get("next_cursor")
        oldest = rows[-1]["attributes"].get("block_timestamp") if rows else None
        if not rows or not cursor:
            return out, True
        if until_ts and oldest and _iso(oldest) < until_ts:
            return out, True
    return out, False


def main_pool(gecko, token):
    """The token's most liquid / most traded Solana pool (1 call)."""
    d = gecko.get(f"/networks/solana/tokens/{token}/pools", page=1)
    rows = d.get("data") or []
    return (rows[0].get("attributes") or {}).get("address") if rows else None


def top_traders(gecko, token):
    d = gecko.get(f"/networks/solana/tokens/{token}/top_traders")
    return (((d.get("data") or {}).get("attributes")) or {}).get("traders") or []


def holders_chart(gecko, token, days="7"):
    d = gecko.get(f"/networks/solana/tokens/{token}/holders_chart", days=days)
    return (((d.get("data") or {}).get("attributes")) or {}).get("token_holders_list") or []


def liquidity_events(gecko, pool):
    d = gecko.get(f"/networks/solana/pools/{pool}/liquidity_events")
    return [r.get("attributes") or {} for r in (d.get("data") or [])]


def trending(gecko):
    """Trending pools on Solana over 5 min and 1 h (attention snapshot; trending_search is not in the Analyst plan)."""
    a = gecko.get("/networks/solana/trending_pools", include="base_token", duration="5m").get("data") or []
    b = gecko.get("/networks/solana/trending_pools", include="base_token", duration="1h").get("data") or []
    return a, b


def _iso(s):
    from datetime import datetime
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
