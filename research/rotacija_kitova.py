"""Rotacija kitova (25.12.2026., vlasnik: "za najveće holdere, odnosno whale-ove za WIF i slične tokene ... Kad oni kupe
neki mid cap ili small cap, to je potencijalno možda rotacija profita, pa bi moglo biti zanimljivo za analizu").

One READ-ONLY pass over what is already stored. No network, no Helius, no AI; no trading code reads the result. The
rules below were fixed before the first result on the server and must not be tuned after it.

Holders   wallets.db veliki_holderi (wallets/povijest.holders: 50k $+ of an established coin held 30+ days, no exchange,
          pool, team); a row stays when he later sells, so whoever rotated out is still here. That table stops at 200M $
          of market cap; holderi.db holder_pos of larger coins is added by the same two limits. A bot / exchange / MEV /
          rugger label takes a wallet out (povijest.skipped), counted
Trades    wallets.db wallet_trades, hype.db chain_trades (+ _dugo) = the webhook, holderi.db holder_buys. insajderi.db
          i2_trades was read AROUND pumps, so a buy known only from there would prove itself: it counts for coverage and
          for sales, never as a measured buy
A buy     100 $+, the wallet's first of that token in 7 days, not a coin he already held over 7 days, not SOL / stable,
          by a wallet that had held a large coin 30 days AND was seen with 50k $+ of it in a dated snapshot (holderi.db
          snap x profile, holder_pos) of the 7 days before the buy. Smaller then: left out, counted. No snapshot then
          (they live 45 days): "size unknown", its own row, never in the main one. Market cap at our entry 30k-100M $
Not SOL   a token swapped straight for a token has no SOL amount: sized by its token count x price where the history has
          it, else only counted; so are the webhook's buys without an amount (paid in USDC)
Price     entry: the first stored point 60 s after the buy, at most 15 min later; exits 1 h / 24 h / 7 d after the entry
          (at most 15 min / 1 h / 6 h late). USD series first, else the SOL prints, never mixed. Net of
          trade/cost.round_trip at 0.1 SOL, never under 3 %. No price, no market cap, not yet old enough: each counted
Controls  (a) the same token at up to 5 random moments within 14 days either side, at least 6 h away
              (every draw is counted; missing exits are compared with the holders' own)
          (b) other tracked wallets' buys (the same rules) in the same size class and week; a cell needs 5 other tokens.
              Under 2M $ only a random sample of ALL their tokens, from 2M $ the collector's whole list too
Counting  every TOKEN weighs the same, however many buys it has. The 95 % interval is the widest of three: resampled by
          token, by day and by person (wallets of one cluster are one). Early / later = the first and second half of the
          days. Under 20 tokens or 5 days in either half, or under 10 people: the line says how many there are, no result
Parts     all; by size class; ROTATION = he sold 1.000 $+ of a large coin in the 7 days before (or swapped it straight for
          this token), against the same wallet's other buys (each less the usual result of its class and week). "Did not
          sell" only where his history or the webhook covers all 7 days; a sale of unknown size: unknown, counted;
          TOGETHER = the second holder (another cluster) within 72 h, entry after the second one's buy
Verdict   "bolje": both differences above zero with their intervals, in both halves, and without the best token.
          "lošije": the mirror. Exits missing too often (over half, or 10 points more than the control): no verdict.
          MAIN question = all buys, 24 h; the other rows are side looks (many rows: some will look good by chance)
Staged    tokens kvaliteta/zdravlje.py found unhealthy are out of both sides and reported apart (today's verdict)

Result: DATA_DIR/rotacija_kitova.json and "rotacija:" lines; counts only, never an address. Job (run_sched, a look every
30 min): once after a deploy that brings a new VERSION, only when the heavy lane is free at that moment; then weekly in
01-06 Zagreb. Bounded: BUDGET_S (each reading has its own share), a hard alarm under 10 min, MEM_MB; cut pricing is a
fixed random sample of tokens. A pass with nothing to say keeps the last good result; after FAILS in a row: weekly only.

    python3 research/rotacija_kitova.py job | now (takes the heavy lane too) | zadnje (prints the last lines)
"""
import array
import bisect
import collections
import datetime as dt
import heapq
import json
import os
import random
import signal
import sqlite3
import statistics
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PREFIX = "rotacija: "
VERSION = 1
D, H = 86400, 3600
BUDGET_S = int(os.environ.get("ROTACIJA_BUDGET_S", "420"))   # reading and pricing; the numbers come after it
ALARM_S = 585                       # the hard end of the process's work, under the promised 10 min
MEM_MB, MEM_HARD_MB = 450, 600      # reading stops at the first, pricing (little extra memory) at the second
MAX_DAYS = 90
HOLD_D, MIN_VALUE = 30, 50_000
MIN_USD = 100.0
NEW_D = 7                           # a wallet's buy of a token counts again after this many days without one
ROT_D = 7
SEEN_D = 7                          # a snapshot this fresh says how large his bag was
MIN_SALE_USD = 1_000.0              # 2 % of the 50k $ floor, all his sales of the 7 days together: less is dust
WEB_GAP = 3 * D                     # the webhook covers a stretch when no two of his rows in it are further apart
TOGETHER_S = 72 * H
DELAY_S, ENTRY_GAP_S = 60, 900
HORIZONS = (("1 h", H, 900), ("24 h", D, H), ("7 d", 7 * D, 6 * H))
MAIN = "24 h"
CLASSES = ((30e3, 300e3, "30k-300k"), (300e3, 2e6, "300k-2M"), (2e6, 15e6, "2-15M"), (15e6, 100e6, "15-100M"))
LIST_FROM = 2e6                     # from here on the midcap collector's list is (nearly) every token there is
MIN_TOKENS, MIN_DAYS, MIN_WHO = 20, 5, 10     # tokens and days in each half, people in all
CELL_MIN = 5
RND_N, RND_SPAN, RND_AWAY = 5, 14 * D, 6 * H
MISS_MAX, MISS_MORE = 0.5, 0.10
B, Q = 300, 0.025
SAMPLE_N, LIST_N, HOLDER_N = 800, 700, 1500   # tokens priced at most: random sample, collector's list, holders' tokens
CTRL_PER_TOKEN = 15
PRINTS_MAX = 20_000                 # stored prints kept per token
PAGE, PAUSE_S = 20_000, 0.02
WIF = "EKPQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"
PAGE_CREDITS, DEEP_PAGES = 10, 5    # Helius history: 10 credits a page of 100; povijest reads at most 5 pages a wallet
WEEK_S = int(6.5 * D)
TRIES, FAILS = 2, 3


def out_path():
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else HERE, "rotacija_kitova.json")


def paths(over=None):
    from wallets import kopija
    p = dict(over or {})
    if "holderi" not in p:
        try:
            from holderi import store
            p["holderi"] = store.db_path()
        except Exception:  # noqa: BLE001
            p["holderi"] = None
    return kopija.paths(p)


def _pause():
    if PAUSE_S:
        time.sleep(PAUSE_S)


def _h(x):
    return zlib.crc32(str(x).encode())


def size_class(mc):
    return next((n for lo, hi, n in CLASSES if mc is not None and lo <= mc < hi), None)


class Bases:
    """The databases, each opened read-only; what is missing or unreadable is noted once and becomes a plain line."""

    def __init__(self, p):
        self.p, self.con, self.missing = p, {}, []

    def get(self, key):
        if key not in self.con:
            from wallets import kopija
            c = kopija._ro(self.p.get(key))
            if c is None:
                self.note(f"{key}.db")
            else:
                c.execute("PRAGMA query_only=1")
            self.con[key] = c
        return self.con[key]

    def note(self, what):
        if what not in self.missing:
            self.missing.append(what)

    def q(self, key, table, sql, args=()):
        c = self.get(key)
        if c is None:
            return []
        try:
            return c.execute(sql, args).fetchall()
        except sqlite3.Error as e:
            self.note(f"{key}.{table}" + ("" if "no such" in str(e) else f" ({e})"[:80]))
            return []

    def pages(self, key, table, cols, where="1", args=()):
        """Every row of a big table in short reads by rowid, a breath between them (the CPU is shared)."""
        last = -1
        while True:
            rows = self.q(key, table, f"SELECT rowid, {cols} FROM {table} WHERE rowid > ? AND {where} ORDER BY rowid "
                                      f"LIMIT {PAGE}", (last, *args))
            if not rows:
                return
            yield [r[1:] for r in rows]
            last = rows[-1][0]
            _pause()

    def close(self):
        for c in self.con.values():
            if c is not None:
                c.close()


# ---------- holders and their trades ------------------------------------------------------------------------------------

def load_holders(b, now):
    """({wallet: {coin: first_ts}}, {coin: symbol}, counts)."""
    from wallets import povijest
    big, sym = {}, {}
    rows = b.q("wallets", "veliki_holderi", "SELECT wallet, mint, symbol, value_usd, first_ts FROM veliki_holderi "
                                            "WHERE first_ts IS NOT NULL")
    still = set()
    for w, m, s, v, f in rows:
        big.setdefault(w, {})[m] = int(f)
        sym[m] = s or sym.get(m)
        if (v or 0) >= MIN_VALUE:
            still.add(w)
    # coins over 200M $: povijest.tier_of() leaves them out, the snapshots may still hold them
    more = b.q("holderi", "holder_pos",
               "SELECT h.wallet, h.mint, h.first_ts, p.symbol FROM holder_pos h JOIN profile p ON p.mint = h.mint AND "
               "p.ts = (SELECT MAX(ts) FROM profile x WHERE x.mint = h.mint) WHERE p.mcap > 200e6 AND h.value_usd >= ? "
               "AND h.first_ts <= ? AND NOT EXISTS (SELECT 1 FROM snap s WHERE s.mint = h.mint AND s.owner = h.wallet "
               "AND s.cls IN ('lp', 'burn', 'exchange', 'team'))", (MIN_VALUE, now - HOLD_D * D))
    for w, m, f, s in more:
        big.setdefault(w, {}).setdefault(m, int(f))
        sym[m] = s or sym.get(m)
        still.add(w)
    out = set()
    con = b.get("wallets")
    if con is not None and big:
        try:
            out = set(povijest.skipped(con, {"holderi_db": b.p.get("holderi")}, set(big)))
        except (sqlite3.Error, ValueError) as e:
            b.note(f"oznake novčanika ({type(e).__name__})")
    for w in out:
        big.pop(w, None)
    per = collections.Counter(m for c in big.values() for m in c)
    seen = b.q("holderi", "profile", "SELECT symbol, mcap FROM profile WHERE mint=? ORDER BY ts DESC LIMIT 1", (WIF,))
    return big, sym, {"holdera": len(big), "sada_50k": len(still & set(big)), "izbaceno_oznaka": len(out),
                      "coina": len(per), "iznad_200M": len({m for _w, m, _f, _s in more}),
                      "po_coinu": [[sym.get(m) or "?", n] for m, n in per.most_common(10)],
                      "wif_holdera": per.get(WIF, 0), "wif_pracen": bool(seen), "wif_mcap": seen[0][1] if seen else None}


def _stables():
    from holderi import profit
    from kol import chainwatch
    return frozenset(profit.SKIP | chainwatch.STABLE)


class Sample:
    """The SAMPLE_N tokens with the smallest hash among all that are ever offered: a uniform random sample in one pass.
    The admission limit only falls, so a token that stays has every buy that was offered."""

    def __init__(self, n):
        self.n, self.heap, self.items = n, [], {}

    def add(self, mint):
        x = self.items.get(mint)
        if x is not None:
            return x
        h = _h(mint)
        if len(self.heap) >= self.n:
            if h >= -self.heap[0][0]:
                return None
            self.items.pop(heapq.heapreplace(self.heap, (-h, mint))[1], None)
        else:
            heapq.heappush(self.heap, (-h, mint))
        x = self.items[mint] = array.array("d")
        return x


def new_buys(rows, days=NEW_D):
    """[(ts, wallet, token)] of one or more wallets -> those without a buy of the same pair in the `days` before."""
    last, out = {}, []
    for ts, w, m in sorted(rows):
        p = last.get((w, m))
        if p is None or ts - p >= days * D:
            out.append((ts, w, m))
        last[(w, m)] = ts
    return out


class Sizes:
    """How large each holder's bag of each large coin was, from dated records only: snap (his share) x the market cap of
    the same snapshot, and holder_pos (one dated value)."""

    def __init__(self, b, big):
        self.x, self.since = {}, None
        for i, w in enumerate(sorted(big)):
            v = {}
            for m, ts, usd, amt in b.q("holderi", "snap", "SELECT s.mint, s.ts, SUM(s.pct) / 100 * p.mcap, SUM(s.amount) "
                                       "FROM snap s JOIN profile p ON p.mint = s.mint AND p.ts = s.ts WHERE s.owner=? "
                                       "GROUP BY s.mint, s.ts", (w,)):
                v.setdefault(m, []).append((ts, usd, amt))
            for m, ts, usd, amt in b.q("holderi", "holder_pos", "SELECT mint, ts, value_usd, amount FROM holder_pos WHERE "
                                       "wallet=?", (w,)):
                v.setdefault(m, []).append((ts, usd, amt))
            for m, rows in v.items():
                rows = sorted((int(t), float(u), float(a or 0)) for t, u, a in rows if t and u is not None)
                if m in big[w] and rows:
                    self.x[(w, m)] = [array.array("d", c) for c in zip(*rows)]
                    self.since = min(self.since or rows[0][0], rows[0][0])
            if i % 50 == 49:
                _pause()

    def _near(self, w, m, t):
        ts, usd, amt = self.x.get((w, m)) or ((), (), ())
        i, j = bisect.bisect_left(ts, t - SEEN_D * D), bisect.bisect_right(ts, t)
        return usd[i:j], amt[i:j]

    def large(self, w, m, t):
        """True / False = seen with / only under MIN_VALUE in the SEEN_D days up to t; None = not seen then."""
        usd, _amt = self._near(w, m, t)
        return max(usd) >= MIN_VALUE if len(usd) else None

    def price(self, w, m, t):
        usd, amt = self._near(w, m, t)
        return next((u / a for u, a in zip(reversed(usd), reversed(amt)) if u > 0 and a > 0), None)


class Trades:
    """The holders' stored transactions, one tx() at a time from every source; a (signature, wallet, token) counts once."""

    def __init__(self, big, sizes, lo, now):
        self.big, self.sizes, self.lo, self.now, self.stable = big, sizes, lo, now, _stables()
        self.cov = {"wallet_trades": {}, "webhook": {}, "holder_buys": {}, "i2_trades": {}}
        self.first, self.sigs, self.n = {}, set(), collections.Counter()
        self.buys, self.pump = [], []          # [(ts, wallet, token)]; pump = known only from the reads around pumps
        self.amount, self.direct = {}, {}      # (ts, wallet, token) -> tokens to be sized / the large coins given for it
        self.sells = {}                        # {wallet: [(ts, large coin, USD or None)]}
        self.read, self.web = {}, {}           # {wallet: (from, to)} of the history read; {wallet: webhook row times}

    def tx(self, src, w, sig, ts, legs):
        """legs: [(token, "buy" | "sell" | "transfer_in" | "transfer_out", USD or None, tokens or None)] of one tx."""
        c = self.cov[src].setdefault(w, [0, ts])
        c[0] += len(legs)
        c[1] = min(c[1], ts)
        self.first[w] = min(self.first.get(w, ts), ts)
        if src == "webhook":
            self.web.setdefault(w, []).append(ts)
        if ts < self.lo - NEW_D * D or ts > self.now:
            return
        legs = [x for x in legs if x[0] is not None and x[0] not in self.stable]
        got = {x[0] for x in legs if x[1] in ("buy", "transfer_in")}
        gave = {x[0] for x in legs if x[1] in ("sell", "transfer_out")} - got
        for m, side, usd, tokens in legs:
            if (sig, w, m) in self.sigs:
                continue
            self.sigs.add((sig, w, m))
            if m in gave:
                # tokens that left with nothing coming back are a transfer, not a sale
                if m in self.big[w] and (side == "sell" or got):
                    px = None if usd or not tokens else self.sizes.price(w, m, ts)
                    self.sells.setdefault(w, []).append((ts, m, usd or (abs(tokens) * px if px else None)))
            elif m in got:
                self._buy(src, (ts, w, m), side, usd, tokens, gave)

    def _buy(self, src, key, side, usd, tokens, gave):
        ts, w, _m = key
        if side != "buy" and not gave:         # an airdrop or his own transfer in
            return
        if src == "i2_trades":
            if (usd or 0) >= MIN_USD:
                self.pump.append(key)
            return
        coins = [c for c in gave if c in self.big[w]]
        inside = ts >= self.lo
        if coins and inside:
            self.n["zamjena_velikog"] += 1
        if (usd or 0) >= MIN_USD:
            self.n["od_100_usd"] += inside
        elif tokens and (gave or src == "webhook"):   # token for token or USDC: sized when its price is read
            self.amount[key] = abs(tokens)
            self.n["po_kolicini"] += inside
        else:
            self.n["zamjena_bez_iznosa" if gave else "ispod_100_usd" if usd else "bez_iznosa"] += inside
            return
        self.buys.append(key)
        if coins:
            self.direct[key] = coins

    def covered(self, w, ts):
        """Do we hold ALL his trades of the ROT_D days before ts? Only a source that shows sales can say so: the history
        read, or webhook rows on both sides with no long silence between (he may have been off the list then)."""
        a, z = self.read.get(w) or (None, None)
        if a and z and a <= ts - ROT_D * D and z >= ts:
            return True
        x = sorted(self.web.get(w) or ())
        i, j = bisect.bisect_right(x, ts - ROT_D * D) - 1, bisect.bisect_left(x, ts)
        return i >= 0 and j < len(x) and all(q - p <= WEB_GAP for p, q in zip(x[i:j], x[i + 1:j + 1]))

    def rotated(self, key):
        """True = he sold MIN_SALE_USD+ of a coin that was large then in the ROT_D days before, or gave it for this very
        token; False = he did not; None = we cannot know; "iznos" = he sold, but the size is not known."""
        ts, w, m = key
        if any(self.sizes.large(w, c, ts) for c in self.direct.get(key, ())):
            return True
        total, unknown = 0.0, False
        for t, c, usd in self.sells.get(w, ()):
            if not ts - ROT_D * D <= t <= ts or c == m or self.big[w][c] + HOLD_D * D > t:
                continue
            large = self.sizes.large(w, c, t)
            if large and usd is not None:
                total += usd
            elif large is not False:
                unknown = True
        if total >= MIN_SALE_USD:
            return True
        return "iznos" if unknown else False if self.covered(w, ts) else None


def holder_rows(b, big, sizes, lo, now, sol_at):
    """Per holder everything stored outside the webhook and the pump reads -> Trades."""
    T = Trades(big, sizes, lo, now)
    for i, w in enumerate(sorted(big)):
        for a, z in b.q("wallets", "wallets", "SELECT history_from, last_tx_ts FROM wallets WHERE wallet=?", (w,)):
            T.read[w] = (a, z)
        n, t0 = (b.q("wallets", "wallet_trades", "SELECT COUNT(*), MIN(ts) FROM wallet_trades WHERE wallet=?", (w,))
                 or [(0, None)])[0]
        txs = {}
        for sig, ts, m, tk, sol, k in b.q("wallets", "wallet_trades", "SELECT sig, ts, mint, tokens, sol, kind FROM "
                                          "wallet_trades WHERE wallet=? AND ts>=?", (w, lo - NEW_D * D)):
            txs.setdefault((sig, int(ts)), []).append((m, k, abs(sol) * sol_at(ts) if sol else None, tk))
        for (sig, ts), legs in txs.items():
            T.tx("wallet_trades", w, sig, ts, legs)
        if n:                                  # the count and the first one of everything, older rows too
            T.cov["wallet_trades"][w] = [n, int(t0)]
            T.first[w] = min(T.first.get(w, int(t0)), int(t0))
        if i % 50 == 49:
            _pause()
    for sig, w, m, ts, usd, sol, tk in b.q("holderi", "holder_buys", "SELECT sig, wallet, token, ts, usd, sol, tokens FROM "
                                           "holder_buys"):
        if w in big:
            T.tx("holder_buys", w, sig, int(ts), [(m, "buy", usd or (abs(sol) * sol_at(ts) if sol else None), tk)])
    return T


def reachable(t, coins, token):
    """True when at t this wallet had already held some large coin other than `token` for HOLD_D days, and `token` was not
    itself an old holding of his. How large the coin was then is large_then()'s question."""
    f = coins.get(token)
    if f is not None and f < t - NEW_D * D:
        return False
    return any(m != token and x + HOLD_D * D <= t for m, x in coins.items())


def large_then(key, coins, sizes):
    """Was one of the coins he had held HOLD_D days large at that moment: True, False, or None when we did not see."""
    ts, w, token = key
    v = [sizes.large(w, m, ts) for m, x in coins.items() if m != token and x + HOLD_D * D <= ts]
    return True if True in v else None if None in v else False


# ---------- prices --------------------------------------------------------------------------------------------------------

def token_prices(pr, mint, prints):
    """kopija.Prices.token() plus the hourly candles, which live longer than the snapshots."""
    from wallets import kopija
    if prints:
        pr.prints[mint] = [(prints[i], prints[i + 1], kopija.S_TRADE) for i in range(0, len(prints), 2)]
    tok = pr.token(mint)
    hours = kopija._q(pr.con("midcap"), "SELECT ts, o, c FROM c1h WHERE token=? AND ts BETWEEN ? AND ?",
                      (mint, pr.lo, pr.hi))
    if hours:
        u = tok["usd"]
        pts = list(zip(u.ts, u.px, u.src))
        have = set(u.ts)                       # a finer point of the same second stands
        for ts, o, c in hours:
            pts += [(t, x, kopija.S_M15) for t, x in ((ts, o), (ts + 3599, c)) if t not in have]
        tok["usd"] = kopija.Series(pts)
    return tok


def measure(tok, mint, t0, now, sol_at, fee, kind=None):
    """One entry DELAY_S after t0: {"st": "ok" | "bez_ulaza" | "bez_mc" | "izvan", "ts", "cls", "kind", "px" (USD),
    "r": {horizon: net return | "mlado" | "nema"}}."""
    from trade import cost
    from wallets import kopija
    best, st = None, "bez_ulaza"
    for k in ((kind,) if kind else ("usd", "sol")):
        ser = tok[k]
        i = ser.first_from(t0 + DELAY_S, ENTRY_GAP_S)
        if i is None or kopija.isolated(ser.px, i):
            continue
        ts, px = ser.ts[i], ser.px[i]
        su = sol_at(ts)
        liq, mc, _s = kopija.entry_liq_mc(mint, k, px, ts, tok, su)
        if mc is None or mc > kopija.MC_MAX:
            st = "bez_mc" if best is None else st
            continue
        cls = size_class(mc)
        rt = max(kopija.RT_FLOOR, cost.round_trip(kopija.SIZE_SOL * su, liq, fee))
        r = {}
        for name, sec, gap in HORIZONS:
            if ts + sec + gap > now:
                r[name] = "mlado"
                continue
            j = ser.first_from(ts + sec, gap)
            if j is None or j <= i or kopija.isolated(ser.px, j):
                r[name] = "nema"
                continue
            g = ser.px[j] / px * (sol_at(ser.ts[j]) / su if k == "sol" else 1.0) - 1
            if liq:                            # never more out than the pool's whole SOL side
                g = min(g, liq / 2 / (kopija.SIZE_SOL * su) - 1)
            r[name] = g - rt
        n = sum(1 for x in r.values() if x != "nema")
        if best is None or n > best[0]:
            best = (n, {"st": "ok" if cls else "izvan", "ts": ts, "cls": cls, "kind": k, "r": r,
                        "px": px * su if k == "sol" else px})
    return best[1] if best else {"st": st}


def random_moments(tok, mint, e, now, sol_at, fee, seed):
    """({horizon: mean net return}, counts) of the same token bought at random moments around event e (the same price
    series). counts: "izvuceno" (every draw), "bez_ulaza" | "bez_mc" | "izvan", and (horizon, "izmjereno" | "nema" |
    "mlado") of the rest: a draw that could not be measured is never just gone."""
    ser = tok[e["kind"]]
    a, z = max(ser.ts[0], e["ts"] - RND_SPAN), min(ser.ts[-1], e["ts"] + RND_SPAN)
    rnd, got, n = random.Random(seed), [], collections.Counter()
    for _ in range(RND_N * 5):
        if len(got) >= RND_N or z <= a:
            break
        t = rnd.randint(a, z)
        if abs(t - e["ts"]) < RND_AWAY:
            continue
        m = measure(tok, mint, t, now, sol_at, fee, e["kind"])
        n["izvuceno"] += 1
        if m["st"] == "ok":
            got.append(m["r"])
        else:
            n[m["st"]] += 1
    out = {}
    for name, _s, _g in HORIZONS:
        v = [r[name] for r in got if isinstance(r[name], float)]
        for r in got:
            n[(name, "izmjereno" if isinstance(r[name], float) else r[name])] += 1
        if v:
            out[name] = sum(v) / len(v)
    return out, n


# ---------- the numbers -----------------------------------------------------------------------------------------------------

def _mean(v):
    return sum(v) / len(v) if v else None


def _by_token(pairs):
    """[(token, value)] -> {token: mean}."""
    g = {}
    for t, x in pairs:
        s = g.setdefault(t, [0.0, 0])
        s[0] += x
        s[1] += 1
    return {t: s / n for t, (s, n) in g.items()}


def _ci(v):
    if len(v) < 50:
        return None
    v = sorted(v)
    return [v[int(Q * len(v))], v[min(len(v) - 1, int((1 - Q) * len(v)))]]


class Cells:
    """What other tracked wallets' buys returned, per horizon and (week, size class), one value a token."""

    def __init__(self, ctrl):
        self.c = {}
        for name, _s, _g in HORIZONS:
            g = {}
            for e in ctrl:
                if isinstance(e["r"][name], float):
                    g.setdefault((e["ts"] // (7 * D), e["cls"]), []).append((e["token"], e["r"][name]))
            self.c[name] = {k: _by_token(v) for k, v in g.items()}
        self.tokens = sorted({e["token"] for e in ctrl})

    def usual(self, name, e, mult=None, memo=None):
        """The mean of e's cell without e's own token; None under CELL_MIN tokens. mult: a resample's token weights,
        memo: a dict that lives as long as that resample (the cell's sums are added up once)."""
        key = (e["ts"] // (7 * D), e["cls"])
        cell = self.c[name].get(key)
        if cell is None or len(cell) - (e["token"] in cell) < CELL_MIN:
            return None
        memo = {} if memo is None else memo
        if key not in memo:
            k = dict.fromkeys(cell, 1) if mult is None else mult
            memo[key] = sum(k.get(t, 0) * x for t, x in cell.items()), sum(k.get(t, 0) for t in cell)
        s, n = memo[key]
        if e["token"] in cell:
            k = 1 if mult is None else mult.get(e["token"], 0)
            s, n = s - k * cell[e["token"]], n - k
        return s / n if n else None


def _resample(tokens, rnd):
    return collections.Counter(rnd.choices(tokens, k=len(tokens))) if tokens else {}


def _who(e):
    return e.get("who") or e["w"]


UNITS = (lambda e: e["token"], lambda e: e["ts"] // D, _who)      # what one interval treats as one independent thing


def _weighed(rows):
    """[(event weight, 1 / number of the token's buys, value)] -> the mean in which every token weighs the same."""
    n = sum(k * q for k, q, _x in rows)
    return sum(k * q * x for k, q, x in rows) / n if n else None


def _widest(boots):
    """The widest of the units' intervals; None unless every one of them was drawn."""
    cis = [_ci(v) for v in boots]
    return [min(c[0] for c in cis), max(c[1] for c in cis)] if all(cis) else None


def _enough(res):
    return (min(res["tokena_ranije"], res["tokena_kasnije"]) >= MIN_TOKENS
            and min(res["dana_ranije"], res["dana_kasnije"]) >= MIN_DAYS and res["osoba"] >= MIN_WHO)


def _halves(use, split):
    """Distinct tokens and days in either half, and people in all."""
    out = {"osoba": len({_who(e) for e in use})}
    for half, late in (("ranije", False), ("kasnije", True)):
        v = [e for e in use if (e["ts"] // D >= split) == late]
        out["tokena_" + half], out["dana_" + half] = len({e["token"] for e in v}), len({e["ts"] // D for e in v})
    return out


def verdict(n_early, n_late, diffs, miss, *miss_c):
    """diffs: [{"mean", "ci", "early", "late", "bez_najboljeg", "bez_najgoreg"}]; miss, miss_c: the share of missing
    exits here and in each control."""
    if min(n_early, n_late) < MIN_TOKENS:
        return "premalo"
    if max(miss, *miss_c) > MISS_MAX or any(miss > c + MISS_MORE for c in miss_c):
        return "rupe"
    if any(d["ci"] is None for d in diffs):    # the time ran out before the resampling: not the same as "no difference"
        return "vrijeme"
    if all(d["ci"][0] > 0 and d["early"] > 0 and d["late"] > 0 and d["bez_najboljeg"] > 0 for d in diffs):
        return "bolje"
    if all(d["ci"][1] < 0 and d["early"] < 0 and d["late"] < 0 and d["bez_najgoreg"] < 0 for d in diffs):
        # a control that lost many more of its exits is the mean of what survived: it proves nobody worse
        return "rupe" if any(c > miss + MISS_MORE for c in miss_c) else "lošije"
    return "nema dokaza"


def _diff(use, val, ci, split):
    tm = _by_token((e["token"], val(e)) for e in use)
    v = sorted(tm.values())
    half = [_mean(list(_by_token((e["token"], val(e)) for e in use if (e["ts"] // D >= split) == late).values()))
            for late in (False, True)]
    return {"mean": _mean(v), "ci": ci, "early": half[0], "late": half[1],
            "bez_najboljeg": _mean(v[:-1]), "bez_najgoreg": _mean(v[1:])}


def _counts(evs, name):
    c = collections.Counter("izmjereno" if isinstance(e["r"][name], float) else e["r"][name] for e in evs)
    return {"izmjereno": c["izmjereno"], "bez_izlaza": c["nema"], "mlado": c["mlado"]}


def _miss(c):
    n = c["izmjereno"] + c["bez_izlaza"]
    return c["bez_izlaza"] / n if n else 0.0


def part(evs, name, cells, split, ctrl, rnd, deadline):
    """One row: the holders' buys `evs` at one horizon against both controls."""
    cnt = _counts(evs, name)
    known = [e for e in evs if isinstance(e["r"][name], float)]
    use = []
    for e in known:
        u = cells.usual(name, e)
        if u is not None and name in e["rnd"]:
            use.append(dict(e, x=e["r"][name], u=u))
    draws = sum((e["rnd_n"] for e in evs), collections.Counter())
    cr = {"izmjereno": draws[(name, "izmjereno")], "bez_izlaza": draws[(name, "nema")], "mlado": draws[(name, "mlado")]}
    res = {"kupnji": len(evs), **cnt, "bez_usporedbe": len(known) - len(use), "usporedeno": len(use),
           "tokena": len({e["token"] for e in use}), "dana": len({e["ts"] // D for e in use}), **_halves(use, split),
           "slucajnih": dict(cr, izvuceno=draws["izvuceno"], bez_ulaza=draws["bez_ulaza"] + draws["bez_mc"],
                             izvan=draws["izvan"])}
    if not _enough(res):
        return dict(res, presuda="premalo")
    per = collections.Counter(e["token"] for e in use)
    rows = [(e, 1 / per[e["token"]], e["x"] - e["rnd"][name]) for e in use]
    keys = [sorted({u(e) for e in use}) for u in UNITS]
    b1, b2 = [[] for _ in UNITS], [[] for _ in UNITS]
    for _ in range(B):
        if time.time() > deadline:
            break
        for i, u in enumerate(UNITS):
            mult, cm, memo = _resample(keys[i], rnd), _resample(cells.tokens, rnd), {}
            v1, v2 = [], []
            for e, q, x in rows:
                k = mult.get(u(e), 0)
                if k:
                    v1.append((k, q, x))
                    c = cells.usual(name, e, cm, memo)
                    if c is not None:
                        v2.append((k, q, e["x"] - c))
            b1[i].append(_weighed(v1))
            if v2:
                b2[i].append(_weighed(v2))
    net = _by_token((e["token"], e["x"]) for e in use)
    a = _diff(use, lambda e: e["x"] - e["rnd"][name], _widest(b1), split)
    c = _diff(use, lambda e: e["x"] - e["u"], _widest(b2), split)
    cls = {e["cls"] for e in evs}
    cc = _counts([e for e in ctrl if e["cls"] in cls], name)
    res.update(neto=_mean(list(net.values())), neto_medijan=statistics.median(net.values()),
               u_plusu=sum(1 for x in net.values() if x > 0) / len(net), prema_slucajnim=a, prema_drugima=c,
               bez_izlaza_udio=_miss(cnt), bez_izlaza_udio_drugi=_miss(cc), bez_izlaza_udio_slucajnih=_miss(cr))
    res["presuda"] = verdict(res["tokena_ranije"], res["tokena_kasnije"], (a, c), _miss(cnt), _miss(cc), _miss(cr))
    return res


def rotation(evs, name, cells, split, rnd, deadline):
    """Buys after a sale of the large coin against the SAME wallet's other buys, both less their cell's usual result."""
    rot0, oth0 = [e for e in evs if e["rot"] is True], [e for e in evs if e["rot"] is False]
    cr, co = _counts(rot0, name), _counts(oth0, name)
    ok = []
    for e in evs:
        if e["rot"] is not None and isinstance(e["r"][name], float):
            u = cells.usual(name, e)
            if u is not None:
                ok.append(dict(e, x=e["r"][name] - u, net=e["r"][name]))
    ok = [e for e in ok if e["rot"] in (True, False)]
    both = {e["w"] for e in ok if e["rot"]} & {e["w"] for e in ok if not e["rot"]}
    rot, oth = [e for e in ok if e["w"] in both and e["rot"]], [e for e in ok if e["w"] in both and not e["rot"]]
    hr, ho = _halves(rot, split), _halves(oth, split)
    res = {"kupnji": len(rot0), **cr, "drugih_kupnji": len(oth0), "drugih_bez_izlaza": co["bez_izlaza"],
           "nepoznato_prije": sum(1 for e in evs if e["rot"] is None),
           "prodaja_bez_iznosa": sum(1 for e in evs if e["rot"] == "iznos"), "novcanika_s_oboje": len(both),
           "usporedeno": len(rot), "tokena": len({e["token"] for e in rot}), "dana": len({e["ts"] // D for e in rot}),
           **{k: min(hr[k], ho[k]) for k in hr}}
    if not _enough(res):
        return dict(res, presuda="premalo")

    def mean(mult, u):
        a = {}
        for e in oth:
            k = 1 if mult is None else mult.get(u(e), 0)
            if k:
                x = a.setdefault(e["w"], [0.0, 0])
                x[0] += k * e["x"]
                x[1] += k
        return {w: x / m for w, (x, m) in a.items()}
    base = mean(None, None)
    per = collections.Counter(e["token"] for e in rot)
    keys, boots = [sorted({u(e) for e in rot + oth}) for u in UNITS], [[] for _ in UNITS]
    for _ in range(B):
        if time.time() > deadline:
            break
        for i, u in enumerate(UNITS):
            mult = _resample(keys[i], rnd)
            ref = mean(mult, u)
            x = _weighed([(mult[u(e)], 1 / per[e["token"]], e["x"] - ref[e["w"]]) for e in rot
                          if e["w"] in ref and mult.get(u(e))])
            if x is not None:
                boots[i].append(x)
    d = _diff(rot, lambda e: e["x"] - base[e["w"]], _widest(boots), split)
    net = _by_token((e["token"], e["net"]) for e in rot)
    res.update(neto=_mean(list(net.values())), neto_medijan=statistics.median(net.values()), prema_ostalima=d,
               bez_izlaza_udio=_miss(cr), bez_izlaza_udio_drugi=_miss(co))
    res["presuda"] = verdict(res["tokena_ranije"], res["tokena_kasnije"], (d,), _miss(cr), _miss(co))
    return res


def together(buys, cluster):
    """[(ts of the second one's buy, token, who)]: two holders of different clusters within TOGETHER_S; once per token and
    NEW_D days."""
    by, out = {}, []
    for ts, w, m in buys:
        by.setdefault(m, []).append((ts, cluster.get(w) or w))
    for m, v in by.items():
        v.sort()
        last = None
        for i, (ts, who) in enumerate(v):
            if last is not None and ts - last < NEW_D * D:
                continue
            if any(o != who and ts - t <= TOGETHER_S for t, o in v[:i]):
                out.append((ts, m, who))
                last = ts
    return sorted(out)


# ---------- the pass ------------------------------------------------------------------------------------------------------------

def coverage(b, big, cov, first, now):
    any_, deep = set(first), {w for w, (_n, t) in cov["wallet_trades"].items()}
    names = {"wallet_trades": "povijest", "webhook": "webhook", "holder_buys": "tjedni pregled kupnji",
             "i2_trades": "čitanja oko pumpi"}
    out = {"s_tradeovima": len(any_), "bez_tradeova": len(big) - len(any_), "s_povijesti": len(deep),
           "izvori": {names[k]: {"novcanika": len(v), "tradeova": sum(x[0] for x in v.values()),
                                 "od": min((x[1] for x in v.values()), default=None)} for k, v in cov.items()},
           "povijest_30d": sum(1 for t in first.values() if t <= now - 30 * D)}
    need = len(big) - len(deep)
    used = b.q("wallets", "helius_credits", "SELECT COUNT(DISTINCT wallet), SUM(credits) FROM helius_credits WHERE "
                                            "method='povijest'")
    out["helius"] = {"novcanika": need, "stranica_najmanje": need, "kredita_najmanje": need * PAGE_CREDITS,
                     "stranica_najvise": need * DEEP_PAGES, "kredita_najvise": need * DEEP_PAGES * PAGE_CREDITS,
                     "dosad_prosjek": round(used[0][1] / used[0][0], 1) if used and used[0][0] and used[0][1] else None}
    return out


def compute(p=None, now=None, budget_s=None, fee=None, log=print):
    from kvaliteta import zdravlje
    from ops import mem
    from trade import cost
    from wallets import kopija, povijest, rang
    t_start, now, res = time.time(), int(now or time.time()), {}
    budget_s = BUDGET_S if budget_s is None else budget_s
    end = t_start + budget_s
    p = paths(p)
    fee = cost.fee_side() if fee is None else fee
    b, cut = Bases(p), []
    lo = now - MAX_DAYS * D

    def phase(what, share, mb):
        """Each reading has a limit of its own: a slow one is cut short, the ones after it still run."""
        till = min(end, time.time() + budget_s * share)

        def over():
            why = "vrijeme" if time.time() > till else "memorija" if (mem.rss_mb() or 0) > mb else None
            if why and f"{what}: {why}" not in cut:
                cut.append(f"{what}: {why}")
            return why is not None
        return over
    sols = rang.sol_usd_days(p.get("market"))
    if not sols:
        b.note("market.price (SOL računat po 150 $)")
    days = {}

    def sol_at(ts):
        d = int(ts) // D
        if d not in days:
            days[d] = rang.sol_at(sols, ts)
        return days[d]
    try:
        big, sym, res_h = load_holders(b, now)
        res.update(v=VERSION, ts=now, holderi=res_h)
        if not big:
            res["pokrivenost"], res["dijelovi"] = None, {}
            if any(x.startswith("wallets") for x in b.missing):
                res["v"] = None                # the list could not be read (a locked file): tried again (due())
            return res
        sizes = Sizes(b, big)
        T = holder_rows(b, big, sizes, lo, now, sol_at)
        # everyone else's buys: a random sample of all their tokens, and the collector's list for 2M $ and up
        stable, bad = _stables(), set()
        for rows in b.pages("wallets", "wallets", "wallet, labels, stats LIKE '%\"bot\": true%'"):
            for w, lab, bot in rows:
                try:
                    if bot or povijest.SKIP_LABELS & set(json.loads(lab or "[]")):
                        bad.add(w)
                except (ValueError, TypeError):
                    pass
        lst = {m for (m,) in b.q("midcap", "tokens", "SELECT mint FROM tokens")}
        lst = {m: array.array("d") for m in sorted(lst, key=_h)[:LIST_N]}
        smp, ids, web, no_sol = Sample(SAMPLE_N), {}, {}, [0]

        def other(ts, w, m, usd):
            """A tracked wallet's buy, kept as (ts, wallet number) when its token is in the sample or on the list."""
            if ts < lo or ts > now or m in stable or w in big or w in bad or m is None:
                return
            if not usd:
                no_sol[0] += 1
                return
            if usd < MIN_USD:
                return
            i = ids.setdefault(w, len(ids))
            for x in (smp.add(m), lst.get(m)):
                if x is not None:
                    x.append(ts)
                    x.append(i)
        over = phase("webhook", 0.30, MEM_MB)
        for tab in ("chain_trades", "chain_trades_dugo"):
            if tab == "chain_trades_dugo" and not b.q("hype", "sqlite_master", "SELECT 1 FROM sqlite_master WHERE name=?",
                                                      (tab,)):
                continue                       # the long copy ships switched off: its absence is no gap
            amt = any(r[1] == "token_amount" for r in b.q("hype", tab, f"PRAGMA table_info({tab})"))
            for rows in b.pages("hype", tab, "sig, wallet, mint, side, ts, sol, " + ("token_amount" if amt else "NULL")):
                for sig, w, m, side, ts, sol, tk in rows:
                    usd = abs(sol) * sol_at(ts) if sol else None
                    if w in big:               # his whole transaction together; the long copy repeats rows
                        web.setdefault((w, sig, int(ts)), {})[m] = (m, side, usd, tk)
                    elif side == "buy":
                        other(int(ts), w, m, usd)
                if over():
                    break
        for (w, sig, ts), legs in web.items():
            T.tx("webhook", w, sig, ts, list(legs.values()))
        del web
        for i, w in enumerate(sorted(big)):
            txs = {}
            for sig, m, ts, side, sol in b.q("insajderi", "i2_trades", "SELECT sig, mint, ts, side, sol FROM i2_trades "
                                             "WHERE wallet=?", (w,)):
                txs.setdefault((sig, int(ts)), []).append((m, side, abs(sol) * sol_at(ts) if sol else None, None))
            for (sig, ts), legs in txs.items():
                T.tx("i2_trades", w, sig, ts, legs)
        res["pokrivenost"] = coverage(b, big, T.cov, T.first, now)
        fresh = [x for x in new_buys(T.buys) if x[0] >= lo]
        held = [x for x in fresh if reachable(x[0], big[x[1]], x[2])]
        then = {x: large_then(x, big[x[1]], sizes) for x in held}
        mine = [x for x in held if then[x] is not False]
        res["kupnje"] = {"od_100_usd": T.n["od_100_usd"], "ispod_100_usd": T.n["ispod_100_usd"],
                         "bez_iznosa": T.n["bez_iznosa"], "zamjena_bez_iznosa": T.n["zamjena_bez_iznosa"],
                         "po_kolicini": T.n["po_kolicini"], "zamjena_velikog": T.n["zamjena_velikog"],
                         "drugih_bez_iznosa": no_sol[0], "novih": len(fresh), "drzi_30_dana": len(held),
                         "uz_veliki_coin": sum(1 for x in held if then[x]), "tada_manje": len(held) - len(mine),
                         "velicina_nepoznata": sum(1 for x in held if then[x] is None), "snimke_od": sizes.since,
                         "samo_iz_pumpi": len(new_buys(T.pump))}
        toks = sorted({m for _t, _w, m in mine}, key=_h)
        res["kupnje"]["tokena"] = len(toks)
        res["kupnje"]["tokena_preko_stropa"] = max(0, len(toks) - HOLDER_N)
        prints, over = {m: array.array("d") for m in toks[:HOLDER_N]}, phase("povijest", 0.35, MEM_MB)
        for rows in b.pages("wallets", "wallet_trades", "wallet, ts, mint, tokens, sol, kind", "ts >= ?", (lo,)):
            for w, ts, m, tk, sol, k in rows:
                if k not in ("buy", "sell"):
                    continue
                if not sol:
                    if k == "buy":
                        other(int(ts), w, m, None)
                    continue
                if k == "buy":
                    other(int(ts), w, m, abs(sol) * sol_at(ts))
                if tk and abs(sol) >= kopija.MIN_PRINT_SOL:
                    x = prints.get(m)
                    if x is None and (m in smp.items or m in lst):
                        x = prints[m] = array.array("d")
                    if x is not None and len(x) < 2 * PRINTS_MAX:
                        x.append(ts)
                        x.append(abs(sol) / abs(tk))
            if over():
                break
            if len(prints) > 2 * (HOLDER_N + LIST_N + SAMPLE_N):   # tokens that fell out of the sample meanwhile
                keep = set(toks) | set(smp.items) | set(lst)
                prints = {m: x for m, x in prints.items() if m in keep}
        cluster = dict(b.q("holderi", "holder_pos", "SELECT wallet, cluster FROM holder_pos WHERE cluster IS NOT NULL"))
        sm_tok = sorted(set(smp.items) | {m for m, x in lst.items() if x}, key=_h)
        if not b.q("midcap", "zdravlje", "SELECT 1 FROM zdravlje LIMIT 1"):
            b.note("midcap.zdravlje (namješteni tokeni nisu izdvojeni)")
        staged = zdravlje.nezdravi(sorted(set(toks) | set(sm_tok)), path=p.get("midcap")) if p.get("midcap") else set()
        by = {}
        for x in mine:
            by.setdefault(x[2], []).append(x)
        others = set(sm_tok)
        # holders' tokens and the others' tokens in turn, both in a fixed random order: a cut pass is a fair sample
        order = []
        for i in range(max(len(toks[:HOLDER_N]), len(sm_tok))):
            order += [(True, toks[i])] if i < min(len(toks), HOLDER_N) else []
            order += [(False, sm_tok[i])] if i < len(sm_tok) else []
        evs, pairs, ctrl = [], [], []
        st, stn, stc = collections.Counter(), collections.Counter(), collections.Counter()
        over = phase("cijene", 1.0, MEM_HARD_MB)
        pr, done = kopija.Prices(p, lo - 60, now), {True: 0, False: 0}
        try:
            for his, m in order:
                if over():
                    break
                tok = token_prices(pr, m, prints.get(m))
                done[his] += 1
                if his:
                    def add(to, ts, w, e):
                        e.update(token=m, w=w, who=cluster.get(w) or w, staged=m in staged)
                        e["rnd"], e["rnd_n"] = random_moments(tok, m, e, now, sol_at, fee, _h(f"{m}{ts}"))
                        to.append(e)
                    whole = []
                    for key in by[m]:
                        ts, w, _m = key
                        e = measure(tok, m, ts, now, sol_at, fee)
                        if e["st"] == "ok" and T.amount.get(key, 1e99) * e["px"] < MIN_USD:
                            e["st"] = "ispod_100_usd"      # a swap whose size only the price could tell
                        (st if then[key] else stn)[e["st"]] += 1
                        if then[key] and e["st"] != "ispod_100_usd":
                            whole.append(key)
                        if e["st"] == "ok":
                            e.update(vel=then[key], rot=T.rotated(key))
                            add(evs, ts, w, e)
                    for ts, _m, w in together(whole, cluster):
                        e = measure(tok, m, ts, now, sol_at, fee)
                        if e["st"] == "ok":
                            add(pairs, ts, w, e)
                        else:
                            st["zajedno_" + e["st"]] += 1
                else:
                    in_sample, x = m in smp.items, smp.items.get(m) or lst.get(m)
                    rows = new_buys((int(x[i]), int(x[i + 1]), m) for i in range(0, len(x), 2))
                    if len(rows) > CTRL_PER_TOKEN:
                        rows = random.Random(_h(m)).sample(rows, CTRL_PER_TOKEN)
                    for ts, _w, _m in rows:
                        e = measure(tok, m, ts, now, sol_at, fee)
                        if e["st"] == "ok" and not in_sample and e["cls"] in (CLASSES[0][2], CLASSES[1][2]):
                            continue           # a small token we know only because it later grew onto the list
                        stc[e["st"]] += 1
                        if e["st"] == "ok" and m not in staged:
                            e["token"] = m
                            ctrl.append(e)
                if (m not in by) or (m not in others):      # a token on both sides comes twice
                    prints.pop(m, None)
                del tok
                if sum(done.values()) % 10 == 0:
                    _pause()
                if sum(done.values()) % 300 == 0:
                    mem.trim()
        finally:
            pr.close()
        res["cijene"] = {"kupnji": dict(st), "nepoznate_velicine": dict(stn), "drugih": dict(stc),
                         "tokena": done[True], "tokena_od": len(toks), "drugih_tokena": done[False], "drugih_tokena_od": len(sm_tok)}
        res["djelomicno"] = cut or None
        # too little was priced to answer anything: not a result, the last good one stays and it is tried again (due())
        if cut and done[True] < min(2 * MIN_TOKENS, max(1, len(toks))):
            res["v"] = None
        res["dijelovi"] = report(evs, pairs, ctrl, time.time() + max(30.0, min(120.0, (end - time.time()) + 60)))
        return res
    finally:
        b.close()
        res.update(nedostaje=list(b.missing), sekundi=round(time.time() - t_start, 1), memorija_mb=mem.rss_mb())


def report(evs, pairs, ctrl, deadline):
    evs, unseen = [e for e in evs if e["vel"]], [e for e in evs if not e["vel"] and not e["staged"]]
    clean = [e for e in evs if not e["staged"]]
    cells = Cells(ctrl)
    rnd = random.Random(7)
    ds = sorted({e["ts"] // D for e in clean})
    split = ds[len(ds) // 2] if ds else 0
    out = {"dana": len(ds), "podjela": split * D, "drugih_kupnji": len(ctrl), "drugih_tokena": len(cells.tokens),
           "namjesteni": {"kupnji": len(evs) - len(clean), "tokena": len({e["token"] for e in evs if e["staged"]})},
           "sve": {}, "razredi": {}, "rotacija": {}, "zajedno": {}, "nepoznata_velicina": {}}
    names = sorted((h[0] for h in HORIZONS), key=lambda n: n != MAIN)   # the main question first, if time runs out
    for name in names:
        out["sve"][name] = part(clean, name, cells, split, ctrl, rnd, deadline)
        st = _by_token((e["token"], e["r"][name]) for e in evs if e["staged"] and isinstance(e["r"][name], float))
        out["namjesteni"][name] = {"tokena": len(st), "neto_medijan": statistics.median(st.values()) if st else None}
    cp = [e for e in pairs if not e["staged"]]
    for name in names:
        out["rotacija"][name] = rotation(clean, name, cells, split, rnd, deadline)
        out["zajedno"][name] = part(cp, name, cells, split, ctrl, rnd, deadline)
    for name in names:
        out["nepoznata_velicina"][name] = part(unseen, name, cells, split, ctrl, rnd, deadline)
    for _lo, _hi, cls in CLASSES:
        v = [e for e in clean if e["cls"] == cls]
        out["razredi"][cls] = {name: part(v, name, cells, split, ctrl, rnd, deadline) for name in names}
    return out


# ---------- the lines ------------------------------------------------------------------------------------------------------------

def _p(x):
    return "?" if x is None else f"{x * 100:+.1f} %".replace(".", ",")


def _d(ts):
    return time.strftime("%d.%m.%Y.", time.gmtime(ts)) if ts else "?"


def _dif(d):
    ci = f" ({_p(d['ci'][0])} do {_p(d['ci'][1])})" if d["ci"] else " (bez raspona)"
    return f"{_p(d['mean'])}{ci}, ranije {_p(d['early'])}, kasnije {_p(d['late'])}"


HR = {"bolje": "BOLJE od usporedbe", "lošije": "LOŠIJE od usporedbe", "nema dokaza": "nema dokaza razlike",
      "vrijeme": "bez presude, ponestalo je vremena za raspon", "rupe": "bez presude, cijena izlaza prečesto nedostaje"}


def _row(title, r):
    base = (f"{title}: {r['kupnji']} kupnji, bez cijene izlaza {r['bez_izlaza']}, još premlado {r['mlado']}"
            + (f", bez usporedbe {r['bez_usporedbe']}" if "bez_usporedbe" in r else "")
            + (f", bez poznatih 7 dana prije {r['nepoznato_prije']}, novčanika s obje vrste kupnji {r['novcanika_s_oboje']}"
               if "nepoznato_prije" in r else ""))
    if r.get("prodaja_bez_iznosa"):
        base += f", s prodajom nepoznatog iznosa prije {r['prodaja_bez_iznosa']}"
    if r["presuda"] == "premalo":
        return (f"{base}. Premalo podataka: tokena u ranijim danima {r['tokena_ranije']}, u kasnijim {r['tokena_kasnije']}, "
                f"treba {MIN_TOKENS} u svakom dijelu; dana {r['dana_ranije']} i {r['dana_kasnije']}, treba {MIN_DAYS} i "
                f"{MIN_DAYS}; različitih vlasnika {r['osoba']}, treba {MIN_WHO}")
    x = r.get("slucajnih")
    if x:
        base += (f"; slučajni trenuci istih tokena: {x['izvuceno']} izvučeno, {x['izmjereno']} izmjereno, bez cijene izlaza "
                 f"{x['bez_izlaza']}, premlado {x['mlado']}, bez ulaza {x['bez_ulaza']}, izvan veličine {x['izvan']}")
    s = (f"{base}. {r['usporedeno']} kupnji, {r['tokena']} tokena, {r['dana']} dana, {r['osoba']} različitih vlasnika: neto "
         f"prosjek {_p(r['neto'])}, medijan {_p(r['neto_medijan'])}")
    for k, n in (("prema_slucajnim", "prema istom tokenu u drugo vrijeme"), ("prema_drugima", "prema drugim novčanicima"),
                 ("prema_ostalima", "prema ostalim kupnjama istih novčanika")):
        if k in r:
            s += f"; {n} {_dif(r[k])}"
    minus = r["presuda"] == "bolje" and min(r["neto"], r["neto_medijan"]) <= 0
    return f"{s}. {HR[r['presuda']]}" + (", ali nakon troška prosjek ili medijan i dalje nije u plusu" if minus else "")


def _rows(title, by, main=""):
    """One line a horizon; a single one when none of the three has enough tokens."""
    if all(r["presuda"] == "premalo" for r in by.values()):
        return [_row(f"{main}{title}, sva tri roka (brojke za {MAIN})", by[MAIN])]
    return [_row((main if name == MAIN else "") + f"{title}, {name}", by[name]) for name, *_ in HORIZONS]


def lines(res):
    h, out = res["holderi"], []
    out.append(f"veliki holderi (50.000 $+ poznatog coina, 30+ dana): {h['holdera']} novčanika u {h['coina']} coina, sada "
               f"još iznad 50.000 $ {h['sada_50k']}; zbog oznake (bot, burza) izbačeno {h['izbaceno_oznaka']}")
    if h["po_coinu"]:
        out.append("najviše holdera po coinu: " + ", ".join(f"{s} {n}" for s, n in h["po_coinu"]))
    mc = f", tržišna vrijednost {h['wif_mcap'] / 1e6:.0f}M $" if h["wif_mcap"] else ""
    out.append(f"WIF: {h['wif_holdera']} poznatih holdera; "
               + (f"imamo snimke holdera{mc}" if h["wif_pracen"] else "nemamo nijednu snimku holdera (popis prati coine "
                                                                       "od 2M do 200M $)"))
    for x in res.get("nedostaje") or ():
        out.append(f"nedostaje ili se ne čita: {x}")
    c = res.get("pokrivenost")
    if not c:
        return [PREFIX + x for x in out + ["nema poznatih velikih holdera, nema se što mjeriti"]]
    out.append(f"pokrivenost: tradeove imamo za {c['s_tradeovima']} od {h['holdera']} holdera "
               f"({c['s_tradeovima'] / h['holdera']:.0%}), dulje od 30 dana za {c['povijest_30d']}, ništa za {c['bez_tradeova']}")
    for n, x in c["izvori"].items():
        out.append(f"izvor {n}: {x['novcanika']} holdera, {x['tradeova']} tradeova"
                   + (f", najstariji {_d(x['od'])}" if x["od"] else ""))
    e = c["helius"]
    out.append(f"SAMO PROCJENA, ništa nije čitano: povijest za preostalih {e['novcanika']} holdera tražila bi "
               f"{e['stranica_najmanje']} do {e['stranica_najvise']} stranica, {e['kredita_najmanje']} do "
               f"{e['kredita_najvise']} Helius kredita (10 po stranici)"
               + (f"; dosad prosječno {e['dosad_prosjek']} po novčaniku" if e["dosad_prosjek"] else ""))
    k, x = res["kupnje"], res["cijene"]
    s = collections.Counter(x["kupnji"])
    out.append(f"kupnje drugih tokena u {MAX_DAYS} dana (100 $+): {k['novih']} novih, {k['drzi_30_dana']} dok je već 30 dana "
               f"držao poznati coin, {k['tokena']} tokena; {k['samo_iz_pumpi']} poznatih samo iz čitanja oko pumpi ne broji se")
    out.append(f"koliko je tada držao (snimke od {_d(k['snimke_od'])}): 50.000 $+ potvrđeno za {k['uz_veliki_coin']} kupnji, "
               f"manje od toga {k['tada_manje']} (ne broji se), nepoznato {k['velicina_nepoznata']} (izdvojeno)")
    out.append(f"kupnje koje nisu plaćene SOL-om: zamjena velikog coina ravno za drugi token {k['zamjena_velikog']}; iznos iz "
               f"količine tokena {k['po_kolicini']}, bez poznatog iznosa pa nemjereno {k['bez_iznosa'] + k['zamjena_bez_iznosa']}"
               f" (od toga zamjena tokena {k['zamjena_bez_iznosa']}); ispod 100 $ {k['ispod_100_usd']}; kod drugih "
               f"novčanika bez iznosa {k['drugih_bez_iznosa']}, njihove zamjene token za token nisu u usporedbi")
    out.append(f"cijena na našem ulazu (1 min kasnije): mjerljivo {s['ok']}, bez cijene {s['bez_ulaza']}, bez tržišne "
               f"vrijednosti {s['bez_mc']}, izvan 30k do 100M $ {s['izvan']}, zamjena ispod 100 $ {s['ispod_100_usd']}")
    if res.get("djelomicno"):
        out.append(f"DJELOMIČNO ({', '.join(res['djelomicno'])}): {x['tokena']} od {x['tokena_od']} tokena holdera, "
                   f"{x['drugih_tokena']} od {x['drugih_tokena_od']} za usporedbu")
    if res["v"] is None:
        return [PREFIX + x_ for x_ in out + ["čitanje je prekinuto prije dovoljno cijena, nema rezultata, pokušava se "
                                                 "ponovno"]]
    if k["tokena_preko_stropa"]:
        out.append(f"preko stropa ostalo nemjereno {k['tokena_preko_stropa']} tokena (slučajan odabir)")
    r = res["dijelovi"]
    out.append(f"usporedba: {r['drugih_kupnji']} kupnji drugih praćenih novčanika u {r['drugih_tokena']} tokena; kasniji "
               f"dani od {_d(r['podjela'])}")
    out += _rows("sve kupnje", r["sve"], "GLAVNO, ")
    out += _rows("rotacija (prodao dio velikog coina do 7 dana prije)", r["rotacija"])
    out += _rows("dva ili više holdera u 72 h", r["zajedno"])
    out += _rows("holder čija veličina tada nije poznata (izdvojeno)", r["nepoznata_velicina"])
    for cls, v in r["razredi"].items():
        out += _rows(f"razred {cls} $", v)
    n = r["namjesteni"]
    out.append(f"namješteni tokeni (izdvojeni iz svega gore): {n['kupnji']} kupnji u {n['tokena']} tokena"
               + "".join(f"; {h_} medijan {_p(n[h_]['neto_medijan'])} ({n[h_]['tokena']} tokena)" for h_, *_ in HORIZONS))
    out.append("trošak je oduzet (nikad ispod 3 %); osim glavnog, redci su sporedni pogledi i poneki može biti slučajan")
    out.append(f"gotovo za {res.get('sekundi')} s, memorija {res.get('memorija_mb')} MB")
    return [PREFIX + x for x in out]


# ---------- the job --------------------------------------------------------------------------------------------------------------

def load(path=None):
    try:
        with open(path or out_path(), encoding="utf-8") as f:
            x = json.load(f)
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def save(res, path=None):
    path = path or out_path()
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def _zagreb(now):
    from zoneinfo import ZoneInfo
    return dt.datetime.fromtimestamp(now, ZoneInfo("Europe/Zagreb"))


def due(res, now):
    """None, "prvi" (no result of this VERSION yet) or "tjedni"; at most TRIES starts a Zagreb day, so a pass that dies is
    not started every half hour, and after FAILS starts in a row without a result only the weekly night one is left."""
    p = res.get("posao") or {}
    if p.get("dan") == _zagreb(now).date().isoformat() and p.get("n", 0) >= TRIES:
        return None
    if p.get("v") == VERSION and p.get("neuspjeha", 0) >= FAILS:
        return "tjedni" if now - (p.get("ts") or 0) >= WEEK_S else None
    if res.get("v") != VERSION:
        return "prvi"
    return "tjedni" if now - (res.get("ts") or 0) >= WEEK_S else None


def _alarm(*_a):
    raise TimeoutError("vrijeme")


def run(now=None, log=print, p=None, path=None, budget_s=None):
    """One pass under the lock the caller holds. True when a result was saved; a pass without one leaves the last good
    result as it was; never raises."""
    now, old = int(now or time.time()), load(path)
    day = _zagreb(now).date().isoformat()
    was = old.get("posao") or {}
    # counted as failed until it proves otherwise: a killed process counts too
    job_ = {"dan": day, "n": (was.get("n", 0) if was.get("dan") == day else 0) + 1, "ts": now, "v": VERSION,
            "neuspjeha": (was.get("neuspjeha", 0) if was.get("v") == VERSION else 0) + 1}
    prev = None
    try:
        save(dict(old, posao=job_), path)
        try:
            prev = signal.signal(signal.SIGALRM, _alarm)
            signal.alarm(ALARM_S)
        except ValueError:                     # not the main thread (tests)
            prev = None
        res = compute(p, now, budget_s, log=log)
        out = lines(res)
        good = res["v"] is not None
        if good:
            save(dict(res, redovi=out, posao=dict(job_, neuspjeha=0)), path)
        else:
            save(dict(old, posao=job_, pokusaj=out), path)
        for x in out:
            log(x)
        return good
    except Exception as e:  # noqa: BLE001 - a measurement never takes its caller down
        log(PREFIX + f"nije uspjelo ({type(e).__name__}: {e})"[:300])
        return False
    finally:
        if prev is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, prev)


def job(log=print, p=None, path=None, clock=time.time):
    from ops import heavy
    now = clock()
    why = due(load(path), now)
    z = _zagreb(now)
    night = 1 <= z.hour < 6
    if why is None or why == "tjedni" and not night:
        return 0
    # the first pass takes the lane only when it is free right now; the weekly one queues, but must end before 06:00
    wait = 0
    if night:
        wait = (z.replace(hour=5, minute=45, second=0, microsecond=0) - z).total_seconds()
        if wait <= 0:
            return 0
    with heavy.slot(wait=wait, label="rotacija_kitova.py") as got:
        if not got:
            log(PREFIX + "drugi teški posao drži bravu, pokušava se kasnije")
        elif due(load(path), clock()) and not (night and _zagreb(clock()).hour >= 6):
            run(now=int(clock()), log=log, p=p, path=path)
    return 0


def main(argv):
    def log(s):
        print(s, flush=True)
    cmd = argv[1] if len(argv) > 1 else "job"
    if cmd == "zadnje":
        res = load()
        for x in res.get("redovi") or res.get("pokusaj") or [PREFIX + "još nema rezultata"]:
            log(x)
        return 0
    try:
        os.nice(max(0, 15 - os.nice(0)))
    except OSError:
        pass
    if cmd == "now":
        from ops import heavy
        with heavy.slot(wait=0, label="rotacija_kitova.py now") as got:
            if got:
                run(log=log)
            else:
                log(PREFIX + "drugi teški posao drži bravu, pokušaj kasnije")
        return 0
    return job(log=log)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
