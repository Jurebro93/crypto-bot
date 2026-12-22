"""Namesake tokens: the same ticker on a CEX or on a much bigger Solana token than the one being bought.

5.11. (1): Filip bought a pump.fun "ARIA" (MC $74k, $61 of volume a day) while watching AriaAI on Binance (MC $27M,
+17 % that day), then asked why his position "never moves". DexScreener's search by symbol finds the real one; if a
token with the same ticker has a market cap at least RATIO times bigger, the buyer is told before and after the buy.
5.11. (2): Jure bought the real USELESS ($126M) and was told it was a copy of a "USELESS COIN" with MC $120,984M: a
dead pair whose FDV DexScreener reports as billions. Hence: only a small buy can be a mix-up, and the namesake must
have real liquidity and a sane market cap.
"""
import time

RATIO = 20            # the namesake must be this many times bigger to count
MIN_BIG = 1_000_000    # and at least this big (two $50k memes with the same name are not a mix-up)
MAX_SANE = 20e9        # above this DexScreener's number is a fake pool (USELESS 5.11.: "MC $120,984M" on a dead pair)
MIN_LIQ = 100_000      # a real big token has real liquidity; a fake pool reports a huge FDV with none
SMALL = 1_000_000      # only a buy this small can be a mix-up: a $126M token is not "a copy" of anything
TTL = 6 * 3600
_CACHE = {}          # token -> (ts, the biggest valid namesake of any size ratio, or None)


def _pairs(symbol):
    from dexscreener import client
    return client.search(symbol)


def check(token, symbol, mcap, pairs=None):
    """None, or {"token","name","mcap","url"} of the biggest Solana token with the same ticker that dwarfs this one.
    22.12.: only the search is remembered for TTL; the size is compared with the mcap of this very call."""
    if not symbol or not mcap or mcap <= 0 or mcap >= SMALL:
        return None
    best = _biggest(token, symbol, pairs)
    return best if best and best["mcap"] >= RATIO * mcap else None


def known(token):
    """Is there a remembered search, so that check() makes no call."""
    hit = _CACHE.get(token)
    return bool(hit and time.time() - hit[0] < TTL)


def valid(mcap, liq):
    """A real big token: not small, not a dead pair with an absurd number."""
    return MIN_BIG <= (mcap or 0) <= MAX_SANE and (liq or 0) >= MIN_LIQ


def _biggest(token, symbol, pairs):
    now = time.time()
    hit = _CACHE.get(token)
    if hit and now - hit[0] < TTL and pairs is None:
        return hit[1]
    try:
        pairs = pairs if pairs is not None else _pairs(symbol)
    except Exception:  # noqa: BLE001
        return None
    best = None
    for p in pairs or []:
        bt = p.get("baseToken") or {}
        if p.get("chainId") != "solana" or bt.get("address") == token:
            continue
        if (bt.get("symbol") or "").strip().upper() != symbol.strip().upper():
            continue
        mc = p.get("marketCap") or p.get("fdv") or 0
        liq = (p.get("liquidity") or {}).get("usd") or 0
        if valid(mc, liq) and (best is None or mc > best["mcap"]):
            best = {"token": bt["address"], "name": bt.get("name") or symbol, "mcap": mc, "url": p.get("url") or ""}
    _CACHE[token] = (now, best)
    return best


def text(hit, symbol, mcap):
    """One Croatian sentence for the buy confirmation and the position card."""
    from ui.html import esc
    from ui.paper import _mc
    return (f'⚠️ <b>Istoimeni token:</b> postoji {esc(hit["name"])} ({esc(symbol)}) s MC {_mc(hit["mcap"])} na adresi '
            f'<code>{esc(hit["token"][:4])}…{esc(hit["token"][-4:])}</code>. Ovaj koji držiš ima MC {_mc(mcap)}: '
            'ako si htio onaj veliki (npr. s Binancea), kupio si kopiju. Provjeri adresu.')
