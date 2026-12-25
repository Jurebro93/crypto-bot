"""What a wallet earned on a token, each trade counted ONCE (25.12.2026.; the live page showed one trade once per price
jump, so its profit repeated).

i2_part has a row per (event, wallet) and an event's buy window reaches 7 days back, so neighbouring jumps of one token
hold the SAME buys and sales: their sol_in / sol_out must never be added up. This is the one place that turns them into
a result; read it from here instead of summing i2_part:

    ishod(own, read, one, sold, evs, mrtav)  (in, out, net, source, holds) of one wallet on one token, the first that
                                  applies: "povijest" its saved history (wallet_trades of a scored wallet) when it
                                  reaches its stored events, "citanje" the trades read around the jumps (i2_trades,
                                  after the older saved ones), only when they hold everything those events hold;
                                  None = not known. The events alone are never a result: out minus in of a jump does
                                  not say how much the wallet still holds. mrtav: the last scoring found the token
                                  dead (wallets.stats "mrtvi"), so what was left unsold is lost and counts
    podloga(...)                  (source, trades) behind that result
    razlika(one)                  out minus in of the events alone, "skok" (only the BNB pages, whose swaps are removed
                                  after a few days, still show it)
    jedan(evs)                    (in, out) when all its events on the token hold one and the same trade, else None
    zbroj(evs)                    (in, out) of its events: the same trade once, separate trades added; None when the
                                  events overlap without being the same (which part repeats cannot be told)
    iz_dogadaja(rows)             zbroj of the stored events with their two flags: a side that was only dust is not known
    parovi(con, pairs)            {(wallet, token): ishod or None}, read in batches
    skupina(rs)                   the results of a group's wallets on one token together; None when one is not known
    jednom(evs)                   the sum over tokens from the events alone (the pure classifiers)

Display only: no class, confirmation or follow list reads a result. ui/skokpodaci (the token page's wallet list and the
wallet page) reads its rows itself and calls ishod with the same input as parovi, so /wallets, the token page and the
wallet page say the same; tests/test_rezultat_offline.py compares them.
"""
import json
import os
import sqlite3

IN_MAX = 400
WAIT_S = 1.5
SLACK_S = 600  # two sources may put the same trade a few minutes apart
COVER = 0.95   # the read trades must hold at least this much of an event's money (sources round the same trade apart)


def pozicija(trades, mrtav=False):
    """wallets.pnl's position of ONE token from (ts, tokens, sol, kind) rows, or None when an amount is missing.
    mrtav: the token is dead, what is left is worth nothing."""
    from wallets import pnl
    if any(t[1] is None or t[2] is None or t[0] is None for t in trades):
        return None
    return pnl.positions([{"mint": "m", "ts": t[0], "tokens": t[1], "sol": t[2], "kind": t[3]} for t in trades],
                         {"m": 0.0} if mrtav else None).get("m")


def pokriva(read, one, evs=()):
    """True when the read trades hold all that the stored events hold. The events are built from more sources than the
    read trades (insajderi/chain.sources), and old BNB swaps are removed (bnb/chain.prune_trades), so a part of the
    trades may be missing here. evs: [(in, out, first buy ts, first sale ts, sales, t0, win_end)]; without them only the
    amounts of `one` can be compared."""
    def has(side, amount, lo, hi):
        got = [abs(t[2] or 0.0) for t in read if t[3] == side and t[0] is not None and lo <= t[0] <= hi]
        return bool(got) and sum(got) >= COVER * (amount or 0.0)
    inf = float("inf")
    if not evs:
        return not one or all(x is None or has(s, x, -inf, inf) for s, x in zip(("buy", "sell"), one))
    for i, o, buy, fs, _n, t0, end in evs:
        if buy is not None and not has("buy", i, buy, inf if t0 is None else t0 - 1):
            return False
        if fs is not None and not has("sell", o, fs, inf if end is None else end):
            return False
    return True


def doseze(own, evs):
    """The saved history reaches the wallet's stored events: its last trade is not older than their buys and sales. A
    wallet last read before the jump has an older result, without the trade we know of."""
    last = max((t[0] for t in own if t[0] is not None), default=0)
    return all(last >= max((x for x in (e[2], e[3]) if x is not None), default=0) - SLACK_S for e in evs)


def podloga(own, read, one, sold=False, evs=()):
    """The trades the result is counted from: ("povijest" | "citanje", rows) or (None, None). sold: we saw it sell into
    a jump; a saved history without any sale is then older than that sale and says nothing about the result."""
    bought = bool(own) and any(t[3] == "buy" for t in own)
    if bought and (not sold or any(t[3] == "sell" for t in own)) and doseze(own, evs):
        return "povijest", own
    ways = [read] if read else []
    if read and bought:   # the older history and what we read after it: later than its last trade, so nothing twice
        last = max((t[0] for t in own if t[0] is not None), default=0)
        ways.insert(0, list(own) + [t for t in read if t[0] is not None and t[0] > last])
    for rows in ways:
        p = pozicija(rows) if {"buy", "sell"} <= {t[3] for t in rows} else None
        if p and p["status"] == "moved":
            break
        if p and p["status"] in ("open", "closed") and p["matched_cost"] > 0 and pokriva(rows, one, evs):
            return "citanje", rows
    return None, None


def ishod(own, read, one, sold=False, evs=(), mrtav=False):
    """See the module text. A position that never sold has no result, only "still holds"."""
    source, rows = podloga(own, read, one, sold, evs)
    if source is None:
        return None
    mrtav = mrtav and source == "povijest"
    p = pozicija(rows, mrtav)
    if not p or p["status"] not in ("open", "closed"):   # moved to another wallet: the result is not known here
        return None
    if source == "citanje":
        return p["cost"], p["proceeds"], p["realized"], source, None
    holds = "da" if not p["sells"] else "dio" if mrtav or p["status"] == "open" else "ne"
    known = p["sells"] and p["matched_cost"] > 0      # sold before the first buy we know of: no cost, no result
    net = p["realized"] + ((p["unrealized"] or 0.0) if mrtav else 0.0)
    return p["cost"], (p["proceeds"] if p["sells"] else None), (net if known else None), source, holds


def razlika(one):
    """(in, out, out - in, "skok", None) of the events alone, None when a side is not known."""
    return (one[0], one[1], one[1] - one[0], "skok", None) if one and None not in one else None


def potpisan(ts, side, amount, value):
    """A read trade (positive amounts and a side) as pozicija's signed row."""
    s = 1 if side == "buy" else -1
    return ts, None if amount is None else s * abs(amount), None if value is None else -s * abs(value), side


def _r(x):
    return round(x, 6) if isinstance(x, float) else x


def jedan(evs):
    """evs: [(in, out, *what else tells two trades apart)] of one wallet on one token. One event, or several with the
    same numbers (the same trade seen from two jumps) -> (in, out); different ones, or an unknown side -> None."""
    if not evs or len({tuple(_r(x) for x in e) for e in evs}) > 1:
        return None
    i, o = evs[0][:2]
    return (i, o) if i and i > 0 and o is not None else None


def zbroj(evs):
    """evs as in pokriva, of one wallet on one token -> (in, out) or None. Neighbouring jumps with the same trade count
    once; jumps whose buys AND sales cannot be the same ones (the later one's first buy is not before the earlier one's
    t0, its first sale is after the earlier one's window) are separate trades and are added."""
    groups = []
    for e in sorted(evs, key=lambda e: e[5] or 0):
        g = groups[-1] if groups else None
        if g and not (all(x[5] is not None and x[6] is not None for x in g)
                      and (e[2] is None or e[2] >= max(x[5] for x in g))
                      and (e[3] is None or e[3] > max(x[6] for x in g))):
            g.append(e)
        else:
            groups.append([e])
    known = [jedan([x[:5] for x in g]) for g in groups]
    if not known or any(k is None for k in known):
        return None
    return sum(k[0] for k in known), sum(k[1] for k in known)


def iz_dogadaja(rows):
    """rows: [(event as in zbroj, bought_before, sold_into)] of one wallet on one token -> (in, out) or None. A buy or a
    sale the job left out as dust (flag 0) is not the trade: 5 SOL in and 0.01 out is a wallet that still holds."""
    return zbroj([(e[0] if bought else None, e[1] if sold else None, *e[2:]) for e, bought, sold in rows])


def dio(i, o, net):
    """(cost of what was sold, sold only a part) from ishod's or skupina's (in, out, net): the result belongs to the
    sold tokens, so its percentage is counted on THEIR cost, not on all that was put in."""
    cost = min(i, o - net)
    return (cost, cost < COVER * i) if cost > 0 else (i, False)


def skupina(rs):
    """[ishod of each wallet of a group that sold] -> (in, out, net), None when any of them is not known."""
    if not rs or any(r is None or r[2] is None or not r[0] or r[0] <= 0 for r in rs):
        return None
    return sum(r[0] for r in rs), sum(r[1] or 0.0 for r in rs), sum(r[2] for r in rs)


def jednom(evs):
    """evs: [(token, in, out, *key)] of one owner's jumps -> the sum with every token's trade once. A token whose jumps
    hold different trades is left out (which part repeats cannot be told from the events). None = nothing is known."""
    by = {}
    for e in evs:
        by.setdefault(e[0], []).append(e[1:])
    known = [x for x in map(jedan, by.values()) if x and x[1] > 0]
    return round(sum(o - i for i, o in known), 4) if known else None


def _marks(n):
    return ",".join("?" * n)


def _only(tokens):
    """(SQL, values): only the wanted tokens' rows leave SQLite. The + keeps the query on the wallet index."""
    ts = sorted(set().union(*tokens.values()))
    return (f" AND +mint IN ({_marks(len(ts))})", ts) if len(ts) <= IN_MAX else ("", [])


def _wallet_db():
    from wallets import store
    return store.DB


def mrtvi(text):
    """The set of tokens in wallets.stats "mrtvi" (json_extract gives text)."""
    try:
        return frozenset(json.loads(text or "[]"))
    except (ValueError, TypeError):
        return frozenset()


def _own(wallets, tokens, path):
    """({(wallet, token): rows}, {(wallet, token) whose rest is dead}) from the saved histories of the scored wallets.
    None when wallets.db is there but cannot be read right now: then nothing is known, a part of it is never used."""
    path = path or _wallet_db()
    out, dead = {}, set()
    only, ts_ = _only(tokens)
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return out, dead
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=WAIT_S)
        for i in range(0, len(wallets), IN_MAX):
            part = wallets[i:i + IN_MAX]
            ws = {w: mrtvi(m) for w, m in con.execute(
                f"SELECT wallet, json_extract(stats, '$.mrtvi') FROM wallets WHERE wallet IN ({_marks(len(part))}) AND "
                "stats IS NOT NULL", part)}
            dead |= {(w, m) for w, ms in ws.items() for m in ms if m in tokens.get(w, ())}
            for w, mint, ts, tok, sol, kind in con.execute(
                    f"SELECT wallet, mint, ts, tokens, sol, kind FROM wallet_trades WHERE wallet IN ({_marks(len(ws))}){only}",
                    (*ws, *ts_)) if ws else ():
                if mint in tokens.get(w, ()):
                    out.setdefault((w, mint), []).append((ts, tok, sol, kind))
    except (sqlite3.Error, OSError) as e:
        print(f"rezultat povijest: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    finally:
        if con is not None:
            con.close()
    return out, dead


def parovi(con, pairs, wallet_db=None, greske=None):
    """{(wallet, token): ishod or None} for the given pairs; con = insajderi.db. When wallets.db cannot be read right
    now every result is None and a word is added to the list `greske`, so a page can say so and not keep the copy."""
    tokens = {}
    for w, t in pairs:
        tokens.setdefault(w, set()).add(t)
    wallets = sorted(tokens)
    if not wallets:
        return {}
    evs, read = {}, {}
    only, ts_ = _only(tokens)
    for i in range(0, len(wallets), IN_MAX):
        part = wallets[i:i + IN_MAX]
        q = _marks(len(part))
        for w, t, *e, bb, inn in con.execute(
                "SELECT p.wallet, e.token, p.sol_in, p.sol_out, p.buy_ts, p.first_sell_ts, p.n_sells, e.t0, e.win_end, "
                "p.bought_before, p.sold_into FROM "
                f"i2_part p CROSS JOIN i2_events e ON e.eid = p.eid WHERE p.wallet IN ({q}) AND "
                "(p.bought_before = 1 OR p.sold_into = 1)", part):
            if t in tokens[w]:
                evs.setdefault((w, t), []).append((tuple(e), bb, inn))
        for w, t, ts, side, sol, tok in con.execute(
                f"SELECT wallet, mint, ts, side, sol, tokens FROM i2_trades WHERE wallet IN ({q}){only}", (*part, *ts_)):
            if t in tokens[w] and side in ("buy", "sell"):
                read.setdefault((w, t), []).append(potpisan(ts, side, tok, sol))
    got = _own(wallets, tokens, wallet_db)
    keys = {(w, t) for w, ts in tokens.items() for t in ts}
    if got is None:
        if greske is not None:
            greske.append("povijest")
        return dict.fromkeys(keys)
    own, dead = got
    out = {}
    for k in keys:
        rows = evs.get(k, [])
        out[k] = ishod(own.get(k), read.get(k), iz_dogadaja(rows), any(r[2] for r in rows), [r[0] for r in rows],
                       k in dead)
    return out
