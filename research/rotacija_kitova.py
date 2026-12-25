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
A buy     100 $+, the wallet's first of that token in 7 days, by a wallet that AT THAT MOMENT had held a large coin 30
          days; not a coin he already held over 7 days, not SOL / stable. Market cap at our entry 30k-100M $
Price     entry: the first stored point 60 s after the buy, at most 15 min later; exits 1 h / 24 h / 7 d after the entry
          (at most 15 min / 1 h / 6 h late). USD series first, else the SOL prints, never mixed. Net of
          trade/cost.round_trip at 0.1 SOL, never under 3 %. No price, no market cap, not yet old enough: each counted
Controls  (a) the same token at up to 5 random moments within 14 days either side, at least 6 h away
          (b) other tracked wallets' buys (the same rules) in the same size class and week; a cell needs 5 other tokens.
              Under 2M $ only a random sample of ALL their tokens, from 2M $ the collector's whole list too
Counting  every TOKEN weighs the same, however many buys it has. The 95 % interval resamples tokens (of both sides).
          Early / later = the first and second half of the days. Under 20 tokens in either half: the line says how many
          there are, no result
Parts     all; by size class; ROTATION = he sold some of a large coin in the 7 days before, against the same wallet's
          other buys (each less the usual result of its class and week; only where we hold his trades of those 7 days);
          TOGETHER = the second holder (another cluster) within 72 h, entry after the second one's buy
Verdict   "bolje": both differences above zero with their intervals, in both halves, and without the best token.
          "lošije": the mirror. Exits missing too often (over half, or 10 points more than the control): no verdict.
          MAIN question = all buys, 24 h; the other rows are side looks (many rows: some will look good by chance)
Staged    tokens kvaliteta/zdravlje.py found unhealthy are out of both sides and reported apart (today's verdict)

Result: DATA_DIR/rotacija_kitova.json and "rotacija:" lines; counts only, never an address. Job (run_sched, a look every
30 min): once after a deploy that brings a new VERSION, only when the heavy lane is free at that moment; then weekly in
01-06 Zagreb. Bounded: BUDGET_S, a hard alarm under 10 min, MEM_MB; a cut pass is a fixed random sample of tokens.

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
MEM_MB = 450
MAX_DAYS = 90
HOLD_D, MIN_VALUE = 30, 50_000
MIN_USD = 100.0
NEW_D = 7                           # a wallet's buy of a token counts again after this many days without one
ROT_D = 7
TOGETHER_S = 72 * H
DELAY_S, ENTRY_GAP_S = 60, 900
HORIZONS = (("1 h", H, 900), ("24 h", D, H), ("7 d", 7 * D, 6 * H))
MAIN = "24 h"
CLASSES = ((30e3, 300e3, "30k-300k"), (300e3, 2e6, "300k-2M"), (2e6, 15e6, "2-15M"), (15e6, 100e6, "15-100M"))
LIST_FROM = 2e6                     # from here on the midcap collector's list is (nearly) every token there is
MIN_TOKENS = 20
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
TRIES = 2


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


def holder_rows(b, big, lo, now, sol_at):
    """Per holder everything stored. -> (coverage, buys [(ts, wallet, token)], sells {wallet: [(ts, coin)]},
    {wallet: first trade we hold}, buys known only from the pump reads)."""
    stable = _stables()
    cov = {"wallet_trades": {}, "webhook": {}, "holder_buys": {}, "i2_trades": {}}
    first, sigs, buys, sells, pump = {}, set(), [], {}, []

    def take(src, w, sig, ts, m, side, usd):
        c = cov[src].setdefault(w, [0, ts])
        c[0] += 1
        c[1] = min(c[1], ts)
        first[w] = min(first.get(w, ts), ts)
        if ts < lo - NEW_D * D or ts > now or m in stable or m is None:
            return
        key = (sig, w, m)
        if key in sigs:
            return
        sigs.add(key)
        if side == "sell" and m in big[w]:
            sells.setdefault(w, []).append((ts, m))
        elif side == "buy" and usd is not None and usd >= MIN_USD:
            (pump if src == "i2_trades" else buys).append((ts, w, m))
    for i, w in enumerate(sorted(big)):
        for n, t0 in b.q("wallets", "wallet_trades", "SELECT COUNT(*), MIN(ts) FROM wallet_trades WHERE wallet=?", (w,)):
            if n:
                cov["wallet_trades"][w] = [0, int(t0)]
                first[w] = int(t0)
        old = cov["wallet_trades"].get(w)
        for sig, ts, m, sol, k in b.q("wallets", "wallet_trades", "SELECT sig, ts, mint, sol, kind FROM wallet_trades "
                                      "WHERE wallet=? AND ts>=?", (w, lo - NEW_D * D)):
            take("wallet_trades", w, sig, int(ts), m, k, abs(sol) * sol_at(ts) if sol else None)
        if old:
            old[0] = n
        if i % 50 == 49:
            _pause()
    for sig, w, m, ts, usd in b.q("holderi", "holder_buys", "SELECT sig, wallet, token, ts, usd FROM holder_buys"):
        if w in big:
            take("holder_buys", w, sig, int(ts), m, "buy", usd)
    return cov, buys, sells, first, pump, take


def reachable(t, coins, token):
    """True when at t this wallet had already held some large coin other than `token` for HOLD_D days, and `token` was not
    itself an old holding of his: what was known then, not what the list says today."""
    f = coins.get(token)
    if f is not None and f < t - NEW_D * D:
        return False
    return any(m != token and x + HOLD_D * D <= t for m, x in coins.items())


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
    """One entry DELAY_S after t0: {"st": "ok" | "bez_ulaza" | "bez_mc" | "izvan", "ts", "cls", "kind",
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
            best = (n, {"st": "ok" if cls else "izvan", "ts": ts, "cls": cls, "kind": k, "r": r})
    return best[1] if best else {"st": st}


def random_moments(tok, mint, e, now, sol_at, fee, seed):
    """{horizon: mean net return} of the same token bought at random moments around event e (the same price series)."""
    ser = tok[e["kind"]]
    a, z = max(ser.ts[0], e["ts"] - RND_SPAN), min(ser.ts[-1], e["ts"] + RND_SPAN)
    rnd, got = random.Random(seed), []
    for _ in range(RND_N * 5):
        if len(got) >= RND_N or z <= a:
            break
        t = rnd.randint(a, z)
        if abs(t - e["ts"]) < RND_AWAY:
            continue
        m = measure(tok, mint, t, now, sol_at, fee, e["kind"])
        if m["st"] == "ok":
            got.append(m["r"])
    out = {}
    for name, _s, _g in HORIZONS:
        v = [r[name] for r in got if isinstance(r[name], float)]
        if v:
            out[name] = sum(v) / len(v)
    return out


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

    def usual(self, name, e, mult=None):
        """The mean of e's cell without e's own token; None under CELL_MIN tokens. mult: a resample's token weights."""
        cell = self.c[name].get((e["ts"] // (7 * D), e["cls"]))
        if cell is None or len(cell) - (e["token"] in cell) < CELL_MIN:
            return None
        s = n = 0.0
        for t, x in cell.items():
            if t != e["token"]:
                k = 1 if mult is None else mult.get(t, 0)
                s += k * x
                n += k
        return s / n if n else None


def _resample(tokens, rnd):
    return collections.Counter(rnd.choices(tokens, k=len(tokens))) if tokens else {}


def verdict(n_early, n_late, diffs, miss, miss_c):
    """diffs: [{"mean", "ci", "early", "late", "bez_najboljeg", "bez_najgoreg"}]."""
    if min(n_early, n_late) < MIN_TOKENS:
        return "premalo"
    if miss > MISS_MAX or miss_c is not None and miss > miss_c + MISS_MORE:
        return "rupe"
    if all(d["ci"] and d["ci"][0] > 0 and d["early"] > 0 and d["late"] > 0 and d["bez_najboljeg"] > 0 for d in diffs):
        return "bolje"
    if all(d["ci"] and d["ci"][1] < 0 and d["early"] < 0 and d["late"] < 0 and d["bez_najgoreg"] < 0 for d in diffs):
        return "lošije"
    return "nema dokaza"


def _diff(use, val, boots, split):
    tm = _by_token((e["token"], val(e)) for e in use)
    v = sorted(tm.values())
    half = [_mean(list(_by_token((e["token"], val(e)) for e in use if (e["ts"] // D >= split) == late).values()))
            for late in (False, True)]
    return {"mean": _mean(v), "ci": _ci(boots), "early": half[0], "late": half[1],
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
    early = {e["token"] for e in use if e["ts"] // D < split}
    late = {e["token"] for e in use if e["ts"] // D >= split}
    res = {"kupnji": len(evs), **cnt, "bez_usporedbe": len(known) - len(use), "usporedeno": len(use),
           "tokena": len({e["token"] for e in use}), "dana": len({e["ts"] // D for e in use}),
           "tokena_ranije": len(early), "tokena_kasnije": len(late)}
    if min(len(early), len(late)) < MIN_TOKENS:
        return dict(res, presuda="premalo")
    by = {}
    for e in use:
        by.setdefault(e["token"], []).append(e)
    toks, d1, d2 = sorted(by), [], []
    own = {t: _mean([e["x"] - e["rnd"][name] for e in v]) for t, v in by.items()}
    for _ in range(B):
        if time.time() > deadline:
            break
        cm, memo = _resample(cells.tokens, rnd), {}
        s1 = s2 = n2 = 0.0
        for t, k in _resample(toks, rnd).items():
            s1 += k * own[t]
            v = []
            for e in by[t]:
                key = (e["ts"] // (7 * D), e["cls"], t)
                if key not in memo:
                    memo[key] = cells.usual(name, e, cm)
                if memo[key] is not None:
                    v.append(e["x"] - memo[key])
            if v:
                s2 += k * sum(v) / len(v)
                n2 += k
        d1.append(s1 / len(toks))
        if n2:
            d2.append(s2 / n2)
    net = _by_token((e["token"], e["x"]) for e in use)
    a = _diff(use, lambda e: e["x"] - e["rnd"][name], d1, split)
    c = _diff(use, lambda e: e["x"] - e["u"], d2, split)
    cls = {e["cls"] for e in evs}
    cc = _counts([e for e in ctrl if e["cls"] in cls], name)
    res.update(neto=_mean(list(net.values())), neto_medijan=statistics.median(net.values()),
               u_plusu=sum(1 for x in net.values() if x > 0) / len(net), prema_slucajnim=a, prema_drugima=c,
               bez_izlaza_udio=_miss(cnt), bez_izlaza_udio_drugi=_miss(cc))
    res["presuda"] = verdict(len(early), len(late), (a, c), _miss(cnt), _miss(cc))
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
    both = {e["w"] for e in ok if e["rot"]} & {e["w"] for e in ok if not e["rot"]}
    rot, oth = [e for e in ok if e["w"] in both and e["rot"]], [e for e in ok if e["w"] in both and not e["rot"]]

    def n(v, late):
        return len({e["token"] for e in v if (e["ts"] // D >= split) == late})
    res = {"kupnji": len(rot0), **cr, "drugih_kupnji": len(oth0), "drugih_bez_izlaza": co["bez_izlaza"],
           "nepoznato_prije": sum(1 for e in evs if e["rot"] is None), "novcanika_s_oboje": len(both),
           "usporedeno": len(rot), "tokena": len({e["token"] for e in rot}), "dana": len({e["ts"] // D for e in rot}),
           "tokena_ranije": min(n(rot, False), n(oth, False)), "tokena_kasnije": min(n(rot, True), n(oth, True))}
    if min(res["tokena_ranije"], res["tokena_kasnije"]) < MIN_TOKENS:
        return dict(res, presuda="premalo")

    def mean(mult):
        s = {}
        for e in oth:
            k = 1 if mult is None else mult.get(e["token"], 0)
            if k:
                a = s.setdefault(e["w"], [0.0, 0])
                a[0] += k * e["x"]
                a[1] += k
        return {w: x / m for w, (x, m) in s.items()}
    base = mean(None)
    toks, boots = sorted({e["token"] for e in rot} | {e["token"] for e in oth}), []
    for _ in range(B):
        if time.time() > deadline:
            break
        mult = _resample(toks, rnd)
        ref = mean(mult)
        tm = _by_token((e["token"], e["x"] - ref[e["w"]]) for e in rot if e["w"] in ref and mult.get(e["token"]))
        n_ = sum(mult[t] for t in tm)
        if n_:
            boots.append(sum(mult[t] * x for t, x in tm.items()) / n_)
    d = _diff(rot, lambda e: e["x"] - base[e["w"]], boots, split)
    net = _by_token((e["token"], e["net"]) for e in rot)
    res.update(neto=_mean(list(net.values())), neto_medijan=statistics.median(net.values()), prema_ostalima=d,
               bez_izlaza_udio=_miss(cr), bez_izlaza_udio_drugi=_miss(co))
    res["presuda"] = verdict(res["tokena_ranije"], res["tokena_kasnije"], (d,), _miss(cr), _miss(co))
    return res


def together(buys, cluster):
    """[(ts of the second one's buy, token)]: two holders of different clusters within TOGETHER_S; once per token and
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
                out.append((ts, m))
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

    def stop(share=1.0):
        if time.time() > t_start + budget_s * share:
            cut.append("vrijeme")
        elif (mem.rss_mb() or 0) > MEM_MB:
            cut.append("memorija")
        return bool(cut)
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
        cov, buys, sells, first, pump, take = holder_rows(b, big, lo, now, sol_at)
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
        smp, ids = Sample(SAMPLE_N), {}

        def other(ts, w, m, usd):
            """A tracked wallet's buy, kept as (ts, wallet number) when its token is in the sample or on the list."""
            if usd is None or usd < MIN_USD or ts < lo or ts > now or m in stable or w in big or w in bad or m is None:
                return
            i = ids.setdefault(w, len(ids))
            for x in (smp.add(m), lst.get(m)):
                if x is not None:
                    x.append(ts)
                    x.append(i)
        for tab in ("chain_trades", "chain_trades_dugo"):
            if tab == "chain_trades_dugo" and not b.q("hype", "sqlite_master", "SELECT 1 FROM sqlite_master WHERE name=?",
                                                      (tab,)):
                continue                       # the long copy ships switched off: its absence is no gap
            for rows in b.pages("hype", tab, "sig, wallet, mint, side, ts, sol"):
                for sig, w, m, side, ts, sol in rows:
                    usd = abs(sol) * sol_at(ts) if sol else None
                    if w in big:
                        take("webhook", w, sig, int(ts), m, side, usd)
                    elif side == "buy":
                        other(int(ts), w, m, usd)
                if stop(0.35):
                    break
        for i, w in enumerate(sorted(big)):
            for sig, m, ts, side, sol in b.q("insajderi", "i2_trades", "SELECT sig, mint, ts, side, sol FROM i2_trades "
                                             "WHERE wallet=?", (w,)):
                take("i2_trades", w, sig, int(ts), m, side, abs(sol) * sol_at(ts) if sol else None)
        res["pokrivenost"] = coverage(b, big, cov, first, now)
        fresh = [x for x in new_buys(buys) if x[0] >= lo]
        mine = [x for x in fresh if reachable(x[0], big[x[1]], x[2])]
        res["kupnje"] = {"od_100_usd": len(buys), "novih": len(fresh), "uz_veliki_coin": len(mine),
                         "samo_iz_pumpi": len(new_buys(pump))}
        toks = sorted({m for _t, _w, m in mine}, key=_h)
        res["kupnje"]["tokena"] = len(toks)
        res["kupnje"]["tokena_preko_stropa"] = max(0, len(toks) - HOLDER_N)
        prints = {m: array.array("d") for m in toks[:HOLDER_N]}
        for rows in b.pages("wallets", "wallet_trades", "wallet, ts, mint, tokens, sol, kind", "ts >= ?", (lo,)):
            for w, ts, m, tk, sol, k in rows:
                if k not in ("buy", "sell") or not sol:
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
            if stop(0.7):
                break
            if len(prints) > 2 * (HOLDER_N + LIST_N + SAMPLE_N):   # tokens that fell out of the sample meanwhile
                keep = set(toks) | set(smp.items) | set(lst)
                prints = {m: x for m, x in prints.items() if m in keep}
        scan_cut = bool(cut)
        cluster = dict(b.q("holderi", "holder_pos", "SELECT wallet, cluster FROM holder_pos WHERE cluster IS NOT NULL"))
        sm_tok = sorted(set(smp.items) | {m for m, x in lst.items() if x}, key=_h)
        if not b.q("midcap", "zdravlje", "SELECT 1 FROM zdravlje LIMIT 1"):
            b.note("midcap.zdravlje (namješteni tokeni nisu izdvojeni)")
        staged = zdravlje.nezdravi(sorted(set(toks) | set(sm_tok)), path=p.get("midcap")) if p.get("midcap") else set()
        by, duo = {}, {}
        for ts, w, m in mine:
            by.setdefault(m, []).append((ts, w))
        for ts, m in together(mine, cluster):
            duo.setdefault(m, []).append(ts)
        others = set(sm_tok)
        # holders' tokens and the others' tokens in turn, both in a fixed random order: a cut pass is a fair sample
        order = []
        for i in range(max(len(toks[:HOLDER_N]), len(sm_tok))):
            order += [(True, toks[i])] if i < min(len(toks), HOLDER_N) else []
            order += [(False, sm_tok[i])] if i < len(sm_tok) else []
        evs, pairs, ctrl, st, stc = [], [], [], collections.Counter(), collections.Counter()
        pr, done = kopija.Prices(p, lo - 60, now), {True: 0, False: 0}
        cache = (None, None)
        try:
            for his, m in ([] if scan_cut else order):
                if stop():
                    break
                tok = token_prices(pr, m, prints.get(m))
                done[his] += 1
                if his:
                    for lst_, items in ((evs, by[m]), (pairs, [(t, None) for t in duo.get(m, ())])):
                        for ts, w in items:
                            e = measure(tok, m, ts, now, sol_at, fee)
                            if lst_ is evs:
                                st[e["st"]] += 1
                            if e["st"] != "ok":
                                if lst_ is pairs:
                                    st["zajedno_" + e["st"]] += 1
                                continue
                            e.update(token=m, w=w, staged=m in staged)
                            e["rnd"] = random_moments(tok, m, e, now, sol_at, fee, _h(f"{m}{ts}"))
                            if w is not None:
                                s = [t for t, c in sells.get(w, ()) if ts - ROT_D * D <= t <= ts and c != m
                                     and big[w][c] + HOLD_D * D <= t]
                                e["rot"] = True if s else False if first[w] <= ts - ROT_D * D else None
                            lst_.append(e)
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
        res["cijene"] = {"kupnji": dict(st), "drugih": dict(stc), "tokena": done[True], "tokena_od": len(toks),
                         "drugih_tokena": done[False], "drugih_tokena_od": len(sm_tok)}
        res["djelomicno"] = sorted(set(cut)) or None
        if scan_cut:                           # nothing was priced: not a result, tried again (due())
            res["v"] = None
        res["dijelovi"] = report(evs, pairs, ctrl, time.time() + max(30.0, min(120.0, (end - time.time()) + 60)))
        return res
    finally:
        b.close()
        res.update(nedostaje=list(b.missing), sekundi=round(time.time() - t_start, 1), memorija_mb=mem.rss_mb())


def report(evs, pairs, ctrl, deadline):
    clean = [e for e in evs if not e["staged"]]
    cells = Cells(ctrl)
    rnd = random.Random(7)
    ds = sorted({e["ts"] // D for e in clean})
    split = ds[len(ds) // 2] if ds else 0
    out = {"dana": len(ds), "podjela": split * D, "drugih_kupnji": len(ctrl), "drugih_tokena": len(cells.tokens),
           "namjesteni": {"kupnji": len(evs) - len(clean), "tokena": len({e["token"] for e in evs if e["staged"]})},
           "sve": {}, "razredi": {}, "rotacija": {}, "zajedno": {}}
    names = sorted((h[0] for h in HORIZONS), key=lambda n: n != MAIN)   # the main question first, if time runs out
    for name in names:
        out["sve"][name] = part(clean, name, cells, split, ctrl, rnd, deadline)
        st = _by_token((e["token"], e["r"][name]) for e in evs if e["staged"] and isinstance(e["r"][name], float))
        out["namjesteni"][name] = {"tokena": len(st), "neto_medijan": statistics.median(st.values()) if st else None}
    cp = [e for e in pairs if not e["staged"]]
    for name in names:
        out["rotacija"][name] = rotation(clean, name, cells, split, rnd, deadline)
        out["zajedno"][name] = part(cp, name, cells, split, ctrl, rnd, deadline)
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
      "rupe": "bez presude, cijena izlaza prečesto nedostaje"}


def _row(title, r):
    base = (f"{title}: {r['kupnji']} kupnji, bez cijene izlaza {r['bez_izlaza']}, još premlado {r['mlado']}"
            + (f", bez usporedbe {r['bez_usporedbe']}" if "bez_usporedbe" in r else "")
            + (f", bez poznatih 7 dana prije {r['nepoznato_prije']}, novčanika s obje vrste kupnji {r['novcanika_s_oboje']}"
               if "nepoznato_prije" in r else ""))
    if r["presuda"] == "premalo":
        return (f"{base}. Premalo podataka: tokena u ranijim danima {r['tokena_ranije']}, u kasnijim {r['tokena_kasnije']}, "
                f"treba {MIN_TOKENS} u svakom dijelu")
    s = (f"{base}. {r['usporedeno']} kupnji, {r['tokena']} tokena, {r['dana']} dana: neto prosjek {_p(r['neto'])}, "
         f"medijan {_p(r['neto_medijan'])}")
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
    out.append(f"kupnje drugih tokena u {MAX_DAYS} dana (100 $+): {k['novih']} novih, {k['uz_veliki_coin']} dok je već 30 dana "
               f"držao veliki coin, {k['tokena']} tokena; {k['samo_iz_pumpi']} poznatih samo iz čitanja oko pumpi ne broji se")
    out.append(f"cijena na našem ulazu (1 min kasnije): mjerljivo {s['ok']}, bez cijene {s['bez_ulaza']}, bez tržišne "
               f"vrijednosti {s['bez_mc']}, izvan 30k do 100M $ {s['izvan']}")
    if res.get("djelomicno"):
        out.append(f"DJELOMIČNO ({', '.join(res['djelomicno'])}): {x['tokena']} od {x['tokena_od']} tokena holdera, "
                   f"{x['drugih_tokena']} od {x['drugih_tokena_od']} za usporedbu")
    if res["v"] is None:
        return [PREFIX + x_ for x_ in out + ["čitanje je prekinuto prije cijena, nema rezultata, pokušava se ponovno"]]
    if k["tokena_preko_stropa"]:
        out.append(f"preko stropa ostalo nemjereno {k['tokena_preko_stropa']} tokena (slučajan odabir)")
    r = res["dijelovi"]
    out.append(f"usporedba: {r['drugih_kupnji']} kupnji drugih praćenih novčanika u {r['drugih_tokena']} tokena; kasniji "
               f"dani od {_d(r['podjela'])}")
    out += _rows("sve kupnje", r["sve"], "GLAVNO, ")
    out += _rows("rotacija (prodao dio velikog coina do 7 dana prije)", r["rotacija"])
    out += _rows("dva ili više holdera u 72 h", r["zajedno"])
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
    not started every half hour."""
    p = res.get("posao") or {}
    if p.get("dan") == _zagreb(now).date().isoformat() and p.get("n", 0) >= TRIES:
        return None
    if res.get("v") != VERSION:
        return "prvi"
    return "tjedni" if now - (res.get("ts") or 0) >= WEEK_S else None


def _alarm(*_a):
    raise TimeoutError("vrijeme")


def run(now=None, log=print, p=None, path=None, budget_s=None):
    """One pass under the lock the caller holds. True when a result was saved; never raises."""
    now, old = int(now or time.time()), load(path)
    day = _zagreb(now).date().isoformat()
    n = (old.get("posao") or {}).get("n", 0) if (old.get("posao") or {}).get("dan") == day else 0
    job_ = {"dan": day, "n": n + 1}
    prev = None
    try:
        save(dict(old, posao=job_), path)
        try:
            prev = signal.signal(signal.SIGALRM, _alarm)
            signal.alarm(ALARM_S)
        except ValueError:                     # not the main thread (tests)
            prev = None
        res = dict(compute(p, now, budget_s, log=log), posao=job_)
        res["redovi"] = lines(res)
        save(res, path)
        for x in res["redovi"]:
            log(x)
        return True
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
        for x in load().get("redovi") or [PREFIX + "još nema rezultata"]:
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
