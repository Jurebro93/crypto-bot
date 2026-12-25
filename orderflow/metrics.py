"""Rolling order flow of a token: the trades of the last 15 minutes, at most the last 300.

  buy_vol, sell_vol  SOL bought and sold in the window
  cvd                cumulative volume delta over the window: buy_vol - sell_vol
  imbalance          cvd / all volume: +1 only buying, -1 only selling
  unique_buyers      different wallets that bought in the last 2 minutes
  price_chg          last price of the window against its first
  absorption         0..1, much volume and little price movement: somebody takes the other side. With cvd < 0 buyers
                     absorb the selling, with cvd > 0 sellers absorb the buying. None without a price or market cap
"""
from collections import deque, namedtuple

WINDOW_S, MAX_TRADES, BUYERS_S = 900, 300, 120
ABS_VOLUME = 0.01     # volume of 1 % of the market cap in the window counts as "much"
ABS_MOVE = 0.05       # a price move of 5 % or more is not absorption

Trade = namedtuple("Trade", "ts side sol wallet price mcap sig")
Metrics = namedtuple("Metrics", "ts trades span_s buy_vol sell_vol cvd imbalance unique_buyers price_chg absorption")


def absorption(volume, mcap, price_chg):
    if not mcap or price_chg is None:
        return None
    return round(min(1.0, volume / mcap / ABS_VOLUME) * max(0.0, 1 - abs(price_chg) / ABS_MOVE), 4)


class TokenOrderFlow:
    def __init__(self, window_s=WINDOW_S, max_trades=MAX_TRADES):
        self.window_s = window_s
        self.trades = deque(maxlen=max_trades)

    def add(self, trade):
        """False for a trade we already have: the token's and a followed wallet's subscription both deliver it."""
        if trade.side not in ("buy", "sell") or any(t.sig == trade.sig for t in self.trades):
            return False
        self.trades.append(trade)
        return True

    def metrics(self, now):
        """The Metrics at `now`, or None when the window is empty."""
        while self.trades and self.trades[0].ts <= now - self.window_s:
            self.trades.popleft()
        if not self.trades:
            return None
        buy = sum(t.sol for t in self.trades if t.side == "buy")
        sell = sum(t.sol for t in self.trades if t.side == "sell")
        volume, cvd = buy + sell, buy - sell
        prices = [t.price for t in self.trades if t.price]
        chg = prices[-1] / prices[0] - 1 if len(prices) > 1 else None
        mcap = next((t.mcap for t in reversed(self.trades) if t.mcap), None)
        return Metrics(
            ts=int(now), trades=len(self.trades), span_s=int(now - self.trades[0].ts),
            buy_vol=round(buy, 4), sell_vol=round(sell, 4), cvd=round(cvd, 4),
            imbalance=round(cvd / volume, 4) if volume else 0.0,
            unique_buyers=len({t.wallet for t in self.trades if t.side == "buy" and t.ts > now - BUYERS_S}),
            price_chg=None if chg is None else round(chg, 5), absorption=absorption(volume, mcap, chg))


class OrderFlowBook:
    """One TokenOrderFlow per followed token. It outlives a reconnect of the feed."""

    def __init__(self, window_s=WINDOW_S, max_trades=MAX_TRADES):
        self.window_s, self.max_trades = window_s, max_trades
        self.tokens, self.changed = {}, set()

    def follow(self, mints):
        """Follow exactly these tokens; the newly followed ones are returned (their window can be filled from the past)."""
        mints = set(mints)
        for gone in set(self.tokens) - mints:
            del self.tokens[gone]
        self.changed &= mints
        new = mints - set(self.tokens)
        for m in new:
            self.tokens[m] = TokenOrderFlow(self.window_s, self.max_trades)
        return new

    def add(self, mint, trade):
        flow = self.tokens.get(mint)
        if flow is not None and flow.add(trade):
            self.changed.add(mint)

    def pending(self, now):
        """{mint: Metrics} of the tokens with new trades since saved()."""
        out = {m: self.tokens[m].metrics(now) for m in self.changed}
        return {m: x for m, x in out.items() if x is not None}

    def saved(self):
        self.changed.clear()
