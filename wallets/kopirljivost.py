"""Kopirljivost svakog novčanika i influencera (27.11.2026, vlasnik: "Izmjeri kopirljivost svakog walleta i
influencera s kašnjenjem 5, 30 i 120 s i stvarnim troškom").

wallets/kopija.py replays the copier over the wallets a RULE picks (the account's view); wallets/rang.py estimates the
lag with one assumed number. This module asks the per-source question: had we copied THIS source, every one of its
signals, `delay` seconds late, at the prices we stored, after the real cost, would it have paid? Local databases only
(read-only), no network, no paid call; the result goes into its own kopirljivost.db.

Sources (the window: the last MAX_DAYS)
  novčanik   wallets.db wallet_trades of every scored wallet (wallets.scored_at set), plus hype.db chain_trades (the
             Helius wallet webhook) of the wallets that have no wallets.db trades, plus insajderi.db i2_trades of the
             tracked insider wallets (i2_smart). One position = his first buy while he holds none (kopija.episodes;
             chain_trades carries no token amount, so there: a buy opens, his first sale closes)
  influencer kol.db calls kind 'call' (no Telegram: kol/tgout), the FIRST call of each (account, token)
The copier (pre-declared, the same for every source)
  entry      the first stored price point at or after signal + delay (5 / 30 / 120 s), at most ENTRY_TOL_S later;
             kopija.Prices: real swap prints to the second first, then 1-min candles (call_candles: open, close) and
             pool snapshots. No point = a MISSED trade (counted, never dropped silently; also a price that cannot be
             real, kopija.price_flag, or an exit without a price)
  exit       a wallet: his first sale + the same delay (kopija.simulate rule "on"); still held at the end of the data:
             marked at the last point, unless the buy is younger than YOUNG_S (then "još otvoreno", not counted).
             A call: the "podaci" follow's default exit (league/copy DATA_TP / DEFAULT_SL / DATA_HOLD_S): +15 % target
             (filled AT the target), -20 % stop (filled at the point that crossed it), else out 1 h after entry
  cost       trade/cost.round_trip(0.1 SOL in USD, the pool's liquidity at our entry): the fee a side calibrated on our
             own measured swaps (trade.db) + the price impact of our size in that pool, never under RT_FLOOR (3 %)
  30k        a trade whose entry market cap is known to be under 30k $ is counted apart and in no number (the owner's
             rule for every automatic buy)
Numbers per (source, delay): signals, missed, under 30k, priced n, median / mean net return, share in plus, the 90 %
interval of the mean (kopija.boot_ci: the cluster bootstrap over token x day), the mean of the NEWER third of the
priced trades. Verdict: "kopirljivo" = at least MIN_N priced, at most half missed, the interval's low end above zero,
the mean without the single best trade above zero (one lucky trade cannot carry it) and the newer third in the plus
(it has to hold on later days too); "premalo podataka" below those counts; else "nije kopirljivo". Nothing here
selects sources for trading and no real-money path reads it.
16.12. (vlasnik, "Da" to: "popravim ta dva pravila"): (1) the median is no longer a condition: a wallet that often
loses a little and now and then wins a lot had a median below zero with the mean, its interval and the newer third
all above zero (27 such wallets at 5 s on 15.12.); the guard against one trade carrying the mean is the mean without
the best trade. (2) A wallet copy we have no price for (65 % of the signals on 15.12.) is ESTIMATED when his own fills
are known (wallets.db / insajderi.db positions: his first buy and first sale, SOL per token): his gross return to his
first sale minus the SHORTFALL measured in the same pass on the trades priced both ways (median of his gross minus our
net, per delay, at least EST_MIN_PAIRS pairs, else EST_FALLBACK; never under RT_FLOOR). Estimated copies are counted
apart (n_est; the measured-only mean is mean_meas) and only what has no price and no fill of his stays "missed". A
source needs MEAS_MIN+ measured copies ("premalo podataka" below) and must be in the plus on the measured ones alone.

Heavy (every stored price of every source's tokens): run_wallets.py kopirljivost --night, 01-06 Zagreb, once a day,
bounded by BUDGET_S; a cut pass is a fixed pseudo-random sample of tokens and says "djelomično".
"""
import bisect
import itertools
import json
import os
import sqlite3
import statistics
import time
import zlib

from wallets import kopija

PREFIX = "kopirljivost: "
D, H = 86400, 3600
DELAYS = (5, 30, 120)
MAX_DAYS = 60
# the price point may be at most this much later than signal + delay. 28.12.: it was 60 while the collector read a price every 90 s; now it
# reads every 150 s, and with 60 our own rows would answer 39 instead of 65 of 100 questions: every wallet known only through them would
# fall over MAX_MISSED. It moves with MIDCAP_EVERY_S (start.sh), two thirds of it as before (tests/test_petina_offline.py)
ENTRY_TOL_S = 100
YOUNG_S = 24 * H            # an unsold buy younger than this at the end of the data is not judged yet
MIN_N = 20
MAX_MISSED = 0.5
EST_MIN_PAIRS = 10          # trades priced both ways (ours and his fills) needed to measure the shortfall of a delay
EST_FALLBACK = 0.08         # shortfall without enough pairs: 15.12. replay entry -0.6, exit -4.0, cost -3.0 points
MEAS_MIN = 5                # measured copies a source needs at least; the measured ones alone must be in the plus
CALL_TP, CALL_SL, CALL_HOLD_S = 0.15, 0.20, 3600   # league/copy DATA_TP 15 %, DEFAULT_SL -20 %, DATA_HOLD_S
EXIT_GAP_S = kopija.EXIT_GAP_S
SIZE_SOL = kopija.SIZE_SOL
RT_FLOOR = kopija.RT_FLOOR
MIN_MC = kopija.MIN_MC
BUDGET_S = int(os.environ.get("KOPIRLJIVOST_BUDGET_S", "1800"))
B = 500
VERDICT_HR = {"kopirljivo": "kopirljivo", "nije": "nije kopirljivo", "malo": "premalo podataka"}
DELAY_HR = {5: "5 s", 30: "30 s", 120: "2 min"}

SCHEMA = """CREATE TABLE IF NOT EXISTS kopirljivost (
    kind TEXT, source TEXT, delay INTEGER, n_sig INTEGER, n_missed INTEGER, n_under INTEGER, n_open INTEGER,
    n INTEGER, med REAL, mean REAL, win REAL, ci_lo REAL, ci_hi REAL, newer_mean REAL, cost_med REAL, lag_med REAL,
    verdict TEXT, updated INTEGER, PRIMARY KEY (kind, source, delay));
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS kp_rad (kind TEXT, source TEXT, delay INTEGER, token TEXT, ts INTEGER, ret REAL, cost REAL,
    lag REAL, flag TEXT, his REAL);
CREATE INDEX IF NOT EXISTS kp_rad_src ON kp_rad (kind, source, delay);"""
CHUNK_MINTS = int(os.environ.get("KOPIRLJIVOST_CHUNK", "3000"))   # tokens whose prints are in memory at once
RESUME_S = 54 * 3600     # a pass stopped this recently is continued (this night or the next two), else started over


def db_path():
    """kopirljivost.db on the persistent disk (DATA_DIR), else next to wallets.db."""
    if os.environ.get("KOPIRLJIVOST_DB"):
        return os.environ["KOPIRLJIVOST_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "kopirljivost.db")
    from wallets import store as wstore
    return os.path.join(os.path.dirname(os.path.abspath(wstore.DB)), "kopirljivost.db")


MIGRATE = (("kp_rad", "his", "REAL"), ("kopirljivost", "n_est", "INTEGER"), ("kopirljivost", "mean_meas", "REAL"),
           ("kopirljivost", "mean_x1", "REAL"))


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    for table, col, typ in MIGRATE:   # 16.12.: the estimate's columns on an older file
        if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    con.commit()
    return con


# ---------- the signals -----------------------------------------------------------------------------------------------

def _ep(mint, t0, sell_ts=None, px0=None, sell_px=None):
    return {"mint": mint, "t0": int(t0), "px0": px0, "sell_ts": sell_ts, "sell_px": sell_px, "ret": None, "sol0": None}


def simple_episodes(rows):
    """[(ts, mint, side)] oldest first, no token amounts (hype.db chain_trades) -> positions: a buy opens one while
    none is open on that token, his first sale after it closes it."""
    out, cur = [], {}
    for ts, m, side in rows:
        if side == "buy" and m not in cur:
            cur[m] = _ep(m, ts)
            out.append(cur[m])
        elif side == "sell" and m in cur:
            cur.pop(m)["sell_ts"] = int(ts)
    return out


def _slim(eps):
    """8.12. (noćni posao: 5 of 5 passes stopped by the memory watchdog): a position kept as a small tuple, not the
    episode dict of ~15 keys; _ep_of() turns it back into what kopija.copy_trade reads."""
    return [(e["mint"], e["t0"], e.get("px0"), e.get("sell_ts"), e.get("sell_px"), e.get("ret")) for e in eps]


def _ep_of(t):
    if isinstance(t, dict):
        return t
    m, t0, px0, sell_ts, sell_px, ret = t
    return {"mint": m, "t0": t0, "px0": px0, "sell_ts": sell_ts, "sell_px": sell_px, "ret": ret}


def wallet_signals(p, lo, hi):
    """{wallet: [position]} of every tracked wallet inside [lo, hi] (see the module text). A position is the compact
    tuple of _slim() (mint, t0, px0, sell_ts, sell_px, ret); _ep_of() gives the dict."""
    return dict(iter_wallet_signals(p, lo, hi))


def iter_wallet_signals(p, lo, hi, have=()):
    """The positions of _iter_wallet_signals() without the buys of tokens ALREADY found staged at that moment (25.12.;
    one found later stays: we would have copied it, and dropping it afterwards would flatter the source)."""
    from kvaliteta import zdravlje
    od = zdravlje.nezdrav_od()
    for w, eps in _iter_wallet_signals(p, lo, hi, have):
        eps = [e for e in eps if e[1] < od.get(e[0], zdravlje.INF)]
        if eps:
            yield w, eps


def _iter_wallet_signals(p, lo, hi, have=()):
    """wallet_signals() one wallet at a time (22.12.: wallets/cekanje.py keeps none of them in memory). have: wallets
    whose positions the caller already holds; they are not read again."""
    out = set(have)
    con = kopija._ro(p.get("wallets"))
    if con is not None:
        try:
            scored = [r[0] for r in kopija._q(con, "SELECT wallet FROM wallets WHERE scored_at IS NOT NULL")]
            for w in scored:
                if w in out:
                    continue
                tr = kopija.trades_of(con, w, lo - 30 * D, hi + 1)
                eps = [e for e in kopija.episodes(tr) if lo <= e["t0"] <= hi and e["sol0"] >= kopija.MIN_SOL]
                if eps:
                    out.add(w)
                    yield w, _slim(eps)
        finally:
            con.close()
    con = kopija._ro(p.get("hype"))
    if con is not None:
        try:
            # 22.12.: sorted by SQLite (on disk, not in memory: 1 M rows took 400 MB as a list), one wallet's rows at a time
            rows = con.execute("SELECT wallet, ts, mint, side, sol FROM chain_trades WHERE ts BETWEEN ? AND ? ORDER BY "
                               "wallet, ts", (lo, hi))
            for w, part in itertools.groupby(rows, key=lambda r: r[0]):
                if w in out:
                    continue
                eps = simple_episodes((ts, m, side) for _w, ts, m, side, sol in part
                                      if side != "buy" or (sol or 0) >= kopija.MIN_SOL)
                if eps:
                    out.add(w)
                    yield w, _slim(eps)
        except sqlite3.Error:
            pass
        finally:
            con.close()
    con = kopija._ro(p.get("insajderi"))
    if con is not None:
        try:
            for (w,) in kopija._q(con, "SELECT wallet FROM i2_smart"):
                if w in out:
                    continue
                rows = kopija._q(con, "SELECT ts, mint, side, sol, tokens FROM i2_trades WHERE wallet = ? AND ts BETWEEN "
                                      "? AND ? ORDER BY ts", (w, lo - 30 * D, hi))
                tr = [{"ts": ts, "mint": m, "kind": side, "tokens": (tok or 0) * (1 if side == "buy" else -1),
                       "sol": (sol or 0) * (-1 if side == "buy" else 1)} for ts, m, side, sol, tok in rows]
                eps = [e for e in kopija.episodes(tr) if lo <= e["t0"] <= hi and e["sol0"] >= kopija.MIN_SOL]
                if eps:
                    out.add(w)
                    yield w, _slim(eps)
        finally:
            con.close()


def call_signals(p, lo, hi):
    """{handle: [(token, ts)]}: the first call of each (account, token) inside [lo, hi], no Telegram."""
    from kol import tgout
    con = kopija._ro(p.get("kol"))
    if con is None:
        return {}
    try:
        rows = kopija._q(con, "SELECT handle, token, MIN(ts) FROM calls WHERE kind = 'call' AND ts BETWEEN ? AND ? "
                              f"AND token IS NOT NULL AND {tgout.sql('handle')} GROUP BY handle, token", (lo, hi))
    finally:
        con.close()
    out = {}
    from kvaliteta import zdravlje
    od = zdravlje.nezdrav_od()   # 25.12.: as in iter_wallet_signals
    for h, tok, ts in rows:
        if ts >= od.get(tok, zdravlje.INF):
            continue
        if h and not h.startswith("w:"):
            out.setdefault(h, []).append((tok, int(ts)))
    return out


# ---------- one copied call --------------------------------------------------------------------------------------------

def simulate_call(t0, delay, ser, hi, tp=CALL_TP, sl=CALL_SL, hold=CALL_HOLD_S, tol=ENTRY_TOL_S, e_px=None, confirm=False):
    """The copier of one call on one series, before cost: None = no price near our entry; else {"ts", "e_px", "x_px"
    (None = no exit price), "why" ("tp" / "stop" / "vrijeme"), "lag", "_i", "_j"}; "young" when the hour is not over
    by the end of the data. e_px: our entry price when it is not the point's own; confirm: the
    target counts only when the next print holds it too (both: wallets/cekanje.py)."""
    et = t0 + delay
    i = ser.first_from(et, tol)
    if i is None:
        return None
    ts, px = ser.ts, ser.px
    e = px[i] if e_px is None else e_px
    out = {"ts": et, "e_px": e, "lag": ts[i] - t0, "x_px": None, "why": None, "_i": i, "_j": None, "young": False,
           "src": ser.src[i]}
    end = et + hold
    if end > hi:
        out["young"] = True
        return out
    for j in range(i + 1, len(ts)):
        if ts[j] > end:
            break
        if px[j] <= e * (1 - sl):
            out.update(x_px=px[j], why="stop", _j=j)
            return out
        if px[j] >= e * (1 + tp) and (not confirm or (j + 1 < len(ts) and px[j + 1] >= e * (1 + tp))):
            out.update(x_px=e * (1 + tp), why="tp", _j=j)
            return out
    j = ser.first_from(end, EXIT_GAP_S)
    if j is None or j <= i:   # nobody traded right after the hour: the last point before it, if it is that recent
        k = bisect.bisect_right(ts, end) - 1
        j = k if k > i and end - ts[k] <= EXIT_GAP_S else None
    if j is not None:
        out.update(x_px=px[j], why="vrijeme", _j=j)
    return out


def call_trade(mint, t0, delay, tok, sol_usd, hi, fee=None, size=SIZE_SOL, floor=RT_FLOOR):
    """One call as copied: {"token", "ts", "ret" (None = missed), "missed", "under", "young", "cost", "lag"}."""
    from trade import cost
    best = None
    for kind in ("sol", "usd"):
        s = simulate_call(t0, delay, tok[kind], hi)
        if s is None:
            continue
        s["kind"] = kind
        if best is None or (best["x_px"] is None and s["x_px"] is not None):
            best = s
        if s["x_px"] is not None or s["young"]:
            break
    if best is None:
        return {"token": mint, "ts": t0 + delay, "ret": None, "missed": True}
    if best["young"]:
        return {"token": mint, "ts": best["ts"], "ret": None, "young": True}
    ser = tok[best["kind"]]
    liq, mc, _sup = kopija.entry_liq_mc(mint, best["kind"], best["e_px"], best["ts"], tok, sol_usd)
    rt = max(floor, cost.round_trip(size * sol_usd, liq, fee))
    t = {"token": mint, "ts": best["ts"], "cost": rt, "lag": best["lag"], "mc": mc, "ret": None}
    bad = any(k is not None and kopija.isolated(ser.px, k) for k in (best["_i"], best["_j"]))
    if mc is not None and mc < MIN_MC:
        t["under"] = True
    elif best["x_px"] is None or bad:
        t["missed"] = True
    else:
        t["ret"] = best["x_px"] / best["e_px"] - 1 - rt
    return t


def wallet_trade(w, ep, delay, tok, sol_usd, hi, fee=None):
    """One wallet position as copied, the same shape as call_trade (kopija.copy_trade, his exit: rule "on")."""
    ep = _ep_of(ep)
    his = his_gross(ep)
    t = kopija.copy_trade(w, ep, delay, "on", tok, sol_usd, fee, SIZE_SOL, RT_FLOOR, hi, gap=ENTRY_TOL_S)
    if t is None:
        return {"token": ep["mint"], "ts": ep["t0"] + delay, "ret": None, "missed": True, "his": his}
    if t["open"] and hi - ep["t0"] < YOUNG_S:
        return {"token": ep["mint"], "ts": t["ts"], "ret": None, "young": True}
    out = {"token": ep["mint"], "ts": t["ts"], "cost": t["cost"], "lag": t["lag"], "mc": t["mc"], "ret": None,
           "his": his}
    if t["mc"] is not None and t["mc"] < MIN_MC:
        out["under"] = True
    elif t["ret"] is None:
        out["missed"] = True
    else:
        out["ret"] = t["ret"]
    return out


def his_gross(ep):
    """His return from his first buy to his first sale (his fills, SOL per token), None when either is unknown, the
    position is still open, or the pair is not a believable price (kopija.price_flag's spirit: x1000 / -99.9 %)."""
    px0, px1 = ep.get("px0"), ep.get("sell_px")
    if not ep.get("sell_ts") or not px0 or not px1 or px0 <= 0 or px1 <= 0:
        return None
    r = px1 / px0 - 1
    return r if -0.999 < r < 1000 else None


def shortfall(pairs):
    """{delay: our shortfall behind his gross} from [(delay, his gross - our net)] of the trades priced both ways."""
    by = {}
    for d, x in pairs:
        if x is not None:
            by.setdefault(d, []).append(x)
    return {d: max(RT_FLOOR, statistics.median(v)) for d, v in by.items() if len(v) >= EST_MIN_PAIRS}


# ---------- the numbers ------------------------------------------------------------------------------------------------

def stats(trs, min_n=MIN_N, b=B, sf=None):
    """One (source, delay): the counts, the numbers and the verdict (see the module text). Returns in fractions.
    sf: the shortfall of this delay measured in the pass (shortfall()); None = EST_FALLBACK."""
    young = sum(1 for t in trs if t.get("young"))
    under = sum(1 for t in trs if t.get("under"))
    meas = [t for t in trs if t.get("ret") is not None]
    gap = max(RT_FLOOR, sf if sf is not None else EST_FALLBACK)
    est = [{"token": t["token"], "ts": t["ts"], "ret": t["his"] - gap, "est": True} for t in trs
           if t.get("missed") and t.get("his") is not None]
    missed = sum(1 for t in trs if t.get("missed")) - len(est)
    ok = sorted(meas + est, key=lambda t: t["ts"])
    n_sig = len(trs) - young - under
    r = [t["ret"] for t in ok]
    rm = [t["ret"] for t in meas]
    s = {"n_sig": n_sig, "n_missed": missed, "n_under": under, "n_open": young, "n": len(ok), "n_est": len(est),
         "med": statistics.median(r) if r else None, "mean": statistics.fmean(r) if r else None,
         "mean_meas": statistics.fmean(rm) if rm else None,
         "mean_x1": (sum(r) - max(r)) / (len(r) - 1) if len(r) > 1 else None,
         "win": sum(1 for x in r if x > 0) / len(r) if r else None, "ci_lo": None, "ci_hi": None, "newer_mean": None,
         "cost_med": statistics.median(t["cost"] for t in meas) if meas else None,
         "lag_med": statistics.median(t["lag"] for t in meas) if meas else None}
    if len(ok) >= 3:
        new = r[len(r) - max(1, len(r) // 3):]
        s["newer_mean"] = statistics.fmean(new)
        ci = kopija.boot_ci(ok, b=b)
        if ci:
            s["ci_lo"], s["ci_hi"] = ci[0] / 100, ci[1] / 100
    if len(ok) < min_n or (n_sig and missed / n_sig > MAX_MISSED) or len(meas) < MEAS_MIN:
        s["verdict"] = "malo"
    elif (s["ci_lo"] is not None and s["ci_lo"] > 0 and (s["mean_x1"] or 0) > 0 and (s["newer_mean"] or 0) > 0
          and (s["mean_meas"] or 0) > 0):
        s["verdict"] = "kopirljivo"
    else:
        s["verdict"] = "nije"
    return s


def headline(by_delay):
    """{delay: verdict} -> one plain sentence for the page."""
    v = {d: by_delay.get(d) for d in DELAYS}
    good = [d for d in DELAYS if v[d] == "kopirljivo"]
    if good == list(DELAYS):
        return "Kopirljivo, i uz kašnjenje od 2 minute"
    if good == [5, 30]:
        return "Kopirljivo ako kopiramo unutar 30 sekundi"
    if good == [5]:
        return "Kopirljivo samo uz vrlo brzo kopiranje"
    if good:
        return "Kopirljivo uz neka kašnjenja: " + ", ".join(DELAY_HR[d] for d in good)
    if any(v[d] == "nije" for d in DELAYS):
        return "Nije kopirljivo"
    return "Premalo podataka"


# ---------- the pass ---------------------------------------------------------------------------------------------------

def _order_key(m):
    """The order the tokens of a pass are priced in (and the resume cursor compares by)."""
    return (zlib.crc32(m.encode()), m)


def _row(kind, src, d, t):
    flag = "y" if t.get("young") else "u" if t.get("under") else "m" if t.get("missed") else None
    return (kind, src, d, t.get("token"), int(t.get("ts") or 0), t.get("ret"), t.get("cost"), t.get("lag"), flag,
            t.get("his"))


def _trade_of(r):
    """A stored kp_rad row (without kind, source, delay) -> the trade dict stats() reads."""
    token, ts, ret, cost, lag, flag = r[:6]
    t = {"token": token, "ts": ts, "ret": ret, "cost": cost, "lag": lag, "his": r[6] if len(r) > 6 else None}
    if flag == "y":
        t["young"] = True
    elif flag == "u":
        t["under"] = True
    elif flag == "m":
        t["missed"] = True
    return t


def compute(p, now, budget_s=BUDGET_S, fee=None, max_days=MAX_DAYS, log=None, work=None):
    """{(kind, source): {delay: stats}} plus the pass's meta. p: kopija.paths().

    8.12. (noćni posao: 5 of 5 night passes stopped by the memory watchdog at ~950-995 MB): the positions are small
    tuples, the tokens are priced CHUNK_MINTS at a time (one Prices and one read of the swap prints per chunk), and the
    copied trades go to the work table kp_rad of `work` (a kopirljivost.db connection) after every chunk, with the
    cursor in kv "rad" ({"hi", "done"}): a pass that was stopped continues from the next chunk within RESUME_S, on the
    same window. Without `work` the trades stay in memory (the tests, a one-off call)."""
    from wallets import rang
    t0 = time.time()
    deadline = t0 + budget_s if budget_s else None
    hi = int(now)
    start, last = 0, None
    if work is not None:
        cur = _kv(work, "rad")
        if isinstance(cur, dict) and 0 <= hi - int(cur.get("hi") or 0) < RESUME_S:
            hi, start = int(cur["hi"]), int(cur.get("done") or 0)
            last = cur.get("last")
        else:
            work.execute("DELETE FROM kp_rad")   # a stale cursor: its rows are scratch of an older pass
            _kv(work, "rad", {"hi": hi, "done": 0})
            work.commit()
    lo = hi - max_days * D
    wal = wallet_signals(p, lo, hi)
    calls = call_signals(p, lo, hi)
    by_mint = {}
    for w, eps in wal.items():
        for e in eps:
            by_mint.setdefault(e[0] if isinstance(e, tuple) else e["mint"], []).append(("novcanik", w, e))
    for h, lst in calls.items():
        for tok, ts in lst:
            by_mint.setdefault(tok, []).append(("influencer", h, ts))
    meta = {"ts": hi, "partial": False, "wallets": len(wal), "influencers": len(calls), "tokens_all": len(by_mint)}
    del wal, calls
    sols = rang.sol_usd_days(p.get("market"))
    order = sorted(by_mint, key=_order_key)
    if isinstance(last, str):
        # 8.12. (review): resume after the last token DONE, by its sort key, not by its index: a token that reached
        # the window between the stop and the retry (a late backfill) would shift the index and price one token twice
        start = bisect.bisect_right([_order_key(m) for m in order], _order_key(last))
    if start and log:
        log(PREFIX + f"nastavljam prekinuti prolaz od tokena {start}")
    trades = {}
    done = start
    for c0 in range(start, len(order), CHUNK_MINTS):
        chunk = order[c0:c0 + CHUNK_MINTS]
        rows = []
        pr = kopija.Prices(p, lo - 60, hi)
        try:
            wcon = kopija._ro(p.get("wallets"))
            if wcon is not None:
                try:
                    if not pr.load_prints(wcon, chunk, deadline):
                        meta["partial"] = True
                finally:
                    wcon.close()
            for mint in chunk:
                if meta["partial"] or (deadline and time.time() > deadline):
                    meta["partial"] = True
                    break
                tok = pr.token(mint)
                for kind, src, sig in by_mint[mint]:
                    for d in DELAYS:
                        if kind == "novcanik":
                            t = wallet_trade(src, sig, d, tok, rang.sol_at(sols, _ep_of(sig)["t0"] + d), hi, fee)
                        else:
                            t = call_trade(mint, sig, d, tok, rang.sol_at(sols, sig + d), hi, fee)
                        rows.append(_row(kind, src, d, t))
                del tok
                done += 1
        finally:
            pr.close()
        if work is not None:
            work.executemany("INSERT INTO kp_rad (kind, source, delay, token, ts, ret, cost, lag, flag, his) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            _kv(work, "rad", {"hi": hi, "done": done, "last": order[done - 1] if done else None})
            work.commit()
        else:
            for r in rows:
                trades.setdefault((r[0], r[1]), {}).setdefault(r[2], []).append(r[3:])
        del rows
        if meta["partial"]:
            break
    meta["tokens"] = done
    res = {}
    # 25.12.: a pass goes on over several nights, so the rows an earlier night stored are asked the same question again
    # (iter_wallet_signals): was the token already found staged when we would have copied it
    from kvaliteta import zdravlje
    od = zdravlje.nezdrav_od() if work is not None else {}

    def smije(d, token, ts):
        return (ts or 0) - d < od.get(token, zdravlje.INF)
    # 16.12.: our shortfall behind his own fills, per delay, on the wallet copies priced both ways (the estimate)
    if work is not None:
        sf = shortfall((d, x) for d, x, tok, ts in work.execute(
            "SELECT delay, his - ret, token, ts FROM kp_rad WHERE kind = 'novcanik' AND ret IS NOT NULL "
            "AND his IS NOT NULL") if smije(d, tok, ts))
    else:
        sf = shortfall((d, x[6] - x[2]) for (kind, _s), by in trades.items() if kind == "novcanik"
                       for d, lst in by.items() for x in lst if x[2] is not None and len(x) > 6 and x[6] is not None)
    meta["shortfall"] = {str(d): round(v, 4) for d, v in sf.items()}
    if work is not None:
        key, acc = None, []
        for r in work.execute("SELECT kind, source, delay, token, ts, ret, cost, lag, flag, his FROM kp_rad "
                              "ORDER BY kind, source, delay"):
            if not smije(r[2], r[3], r[4]):
                continue
            if (r[0], r[1], r[2]) != key:
                if key is not None:
                    res.setdefault(key[:2], {})[key[2]] = stats([_trade_of(x) for x in acc], sf=sf.get(key[2]))
                key, acc = (r[0], r[1], r[2]), []
            acc.append(r[3:])
        if key is not None:
            res.setdefault(key[:2], {})[key[2]] = stats([_trade_of(x) for x in acc], sf=sf.get(key[2]))
    else:
        res = {k: {d: stats([_trade_of(x) for x in v.get(d, [])], sf=sf.get(d)) for d in DELAYS}
               for k, v in trades.items()}
    for k, v in res.items():
        for d in DELAYS:
            v.setdefault(d, stats([]))
    meta["secs"] = round(time.time() - t0, 1)
    meta["ran"] = int(now)       # when this run started; "ts" is the window's end, older for a continued pass
    if start:
        meta["resumed_from"] = start
    return res, meta


def _kv(con, key, value=None):
    if value is None:
        try:
            r = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
            return json.loads(r[0]) if r else None
        except (sqlite3.Error, ValueError, TypeError):
            return None
    con.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))
    return value


def save(res, meta, path=None, con=None):
    """The pass into kopirljivost.db in ONE transaction: a cut pass only adds and replaces rows; a full one replaces
    the table and stamps kv "zadnji_potpun" (the last complete pass, for the pages). A full pass spends its work
    rows and cursor in the same transaction, so a stop at any point leaves the last complete result in place.
    25.12.: a pass cut by its time budget keeps both and the next night goes on from there (compute, RESUME_S). They were
    deleted here before, so every night read the same first part and no pass was complete from 14.12. on."""
    own = con is None
    con = con or connect(path)
    try:
        if not meta.get("partial"):
            con.execute("DELETE FROM kopirljivost")
        now = meta["ts"]
        for (kind, src), by in res.items():
            for d, s in by.items():
                con.execute("INSERT OR REPLACE INTO kopirljivost (kind, source, delay, n_sig, n_missed, n_under, "
                            "n_open, n, med, mean, win, ci_lo, ci_hi, newer_mean, cost_med, lag_med, verdict, updated, "
                            "n_est, mean_meas, mean_x1) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (kind, src, d, s["n_sig"], s["n_missed"], s["n_under"], s["n_open"], s["n"], s["med"],
                             s["mean"], s["win"], s["ci_lo"], s["ci_hi"], s["newer_mean"], s["cost_med"], s["lag_med"],
                             s["verdict"], now, s.get("n_est"), s.get("mean_meas"), s.get("mean_x1")))
        con.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (json.dumps(meta),))
        if not meta.get("partial"):
            con.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji_potpun', ?)", (json.dumps(now),))
            con.execute("DELETE FROM kp_rad")         # scratch of this pass, not collected data
            con.execute("DELETE FROM kv WHERE key = 'rad'")
        con.commit()
    finally:
        if own:
            con.close()


def last_complete(path=None):
    """Unix time of the last complete pass (kv zadnji_potpun; an older database: zadnji when it was not cut), else
    None. For the pages and the health report."""
    con = kopija._ro(path or db_path())
    if con is None:
        return None
    try:
        v = _kv(con, "zadnji_potpun")
        if v is None:
            z = _kv(con, "zadnji")
            v = z.get("ts") if isinstance(z, dict) and not z.get("partial") else None
        return int(v) if v else None
    finally:
        con.close()


def summary_line(res, meta):
    cnt = {}
    for (kind, _s), by in res.items():
        for d in DELAYS:
            v = by[d]["verdict"]
            cnt[(kind, d, v)] = cnt.get((kind, d, v), 0) + 1
    parts = []
    for kind in ("novcanik", "influencer"):
        n = sum(1 for k in res if k[0] == kind)
        per = "; ".join(f"{DELAY_HR[d]} {cnt.get((kind, d, 'kopirljivo'), 0)} kopirljivo / "
                        f"{cnt.get((kind, d, 'nije'), 0)} nije / {cnt.get((kind, d, 'malo'), 0)} premalo"
                        for d in DELAYS)
        parts.append(f"{'novčanika' if kind == 'novcanik' else 'influencera'} {n} ({per})")
    return (PREFIX + ", ".join(parts) + f"; tokena {meta.get('tokens')}/{meta.get('tokens_all')}"
            + (" (djelomično)" if meta.get("partial") else "") + f", {meta.get('secs')} s")


def run(now=None, log=print, p=None, budget_s=None, fee=None, path=None, save_=True):
    """One pass; never raises. -> (res, meta) or ({}, {}). With save_ the copied trades go to kopirljivost.db after
    every chunk of tokens (the resumable cursor, see compute)."""
    now = int(now or time.time())
    con = None
    try:
        con = connect(path) if save_ else None
        res, meta = compute(kopija.paths(p), now, BUDGET_S if budget_s is None else budget_s, fee, log=log, work=con)
        if save_:
            save(res, meta, con=con)
        log(summary_line(res, meta))
        return res, meta
    except Exception as e:  # noqa: BLE001 - a measurement never takes its caller down
        try:
            log(PREFIX + f"nije uspio ({type(e).__name__}: {e})")
        except Exception:  # noqa: BLE001
            pass
        return {}, {}
    finally:
        if con is not None:
            con.close()


def last_run(path=None):
    con = kopija._ro(path or db_path())
    if con is None:
        return {}
    try:
        r = kopija._q(con, "SELECT value FROM kv WHERE key = 'zadnji'")
        return json.loads(r[0][0]) if r else {}
    except ValueError:
        return {}
    finally:
        con.close()


def copyable(delay=30, path=None, limit=None):
    """Wallets "kopirljivo" at `delay` in the last stored pass, best low end of the interval first (16.12., vlasnik:
    the demo copies them; kol/chainwatch follows them so their buys reach it). [] without the file."""
    con = kopija._ro(path or db_path())
    if con is None:
        return []
    try:
        rows = kopija._q(con, "SELECT source FROM kopirljivost WHERE kind = 'novcanik' AND delay = ? AND verdict = "
                              "'kopirljivo' ORDER BY ci_lo DESC, source" + (f" LIMIT {int(limit)}" if limit else ""),
                         (delay,))
        return [r[0] for r in rows]
    finally:
        con.close()


def for_source(kind, source, path=None):
    """{delay: row dict} stored for one source, {} when none. 25.12. (review): a file that cannot be read now (locked) raises
    sqlite3.Error: read as "nothing measured" the wallet's page said we do not know, against a stored measurement."""
    con = kopija._ro(path or db_path())
    if con is None:
        return {}
    try:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM kopirljivost WHERE kind = ? AND source = ?", (kind, source)).fetchall()
        return {int(r["delay"]): dict(r) for r in rows}
    finally:
        con.close()


def ne_kopira(by):
    """True when the copy measurement says no: some delay is "nije" and none is "kopirljivo", so headline() of the box
    reads "Nije kopirljivo". by: for_source()'s rows. Without a verdict (nothing measured, too little) it is False."""
    v = {(by.get(d) or {}).get("verdict") for d in DELAYS}
    return "nije" in v and "kopirljivo" not in v


def ne_kopiraju(kind="novcanik", path=None):
    """The sources of a kind the copy measurement says no to (ne_kopira), in one read; an empty set without the file.
    25.12. (display only): the wallet page and the lists on /wallets say the same as the box, never "kopirljiv"."""
    con = kopija._ro(path or db_path())
    if con is None:
        return set()
    try:
        by = {}
        for s, d, v in kopija._q(con, "SELECT source, delay, verdict FROM kopirljivost WHERE kind = ?", (kind,)):
            by.setdefault(s, {})[int(d)] = {"verdict": v}
    finally:
        con.close()
    return {s for s, rows in by.items() if ne_kopira(rows)}


# ---------- the page box -----------------------------------------------------------------------------------------------

def box(kind, source, path=None):
    """The small "Kopirljivost" box for the wallet / influencer page (ui/redak Html), "" when nothing is stored.
    Plain words: per delay the average after cost and the verdict; no formulas, weights or thresholds. 16.12.: the
    average, not the median (the verdict no longer asks the median), and how many copies were estimated."""
    try:
        by = for_source(kind, source, path)
    except Exception:  # noqa: BLE001 - a page never breaks on this box
        return ""
    if not by:
        return ""
    from ui import redak as rd
    items = []
    for d in DELAYS:
        r = by.get(d)
        if not r:
            continue
        v = r["verdict"]
        n = r["n"] or 0
        reason = (f"{n} {'kopiranje' if n % 10 == 1 and n % 100 != 11 else 'kopiranja'} s cijenom"
                  + (f" (od toga {r['n_est']} procijenjeno iz njegovih cijena)" if r.get("n_est") else "")
                  + (f", {r['n_missed']} bez cijene" if r.get("n_missed") else ""))
        avg = r.get("mean")
        items.append({"name": f"Kasnimo {DELAY_HR[d]}", "reason": reason,
                      "value": rd.pct(avg, 1, frac=True) if avg is not None else "–",
                      "value_tone": rd.tone(avg) if avg is not None else None,
                      "sub": VERDICT_HR.get(v, v),
                      "sub_tone": {"kopirljivo": "pos", "nije": "neg"}.get(v, "mut")})
    if not items:
        return ""
    word = headline({d: (by.get(d) or {}).get("verdict") for d in DELAYS})
    return (rd.section("Kopirljivost")
            + rd.raw(f'<p class="ms-hint">{rd.h(word)}. Što bismo u prosjeku zaradili po tradeu da ga kopiramo s '
                     "kašnjenjem, nakon stvarnog troška kupnje i prodaje.</p>")
            + rd.rows(items) + _fresh_line(by, path))


def _fresh_line(by, path=None):
    """8.12. (noćni posao): one line with the date of the last COMPLETE pass, so the box no longer implies a nightly
    refresh that did not happen; "" when nothing is known."""
    from ui import redak as rd
    try:
        ts = last_complete(path)
    except Exception:  # noqa: BLE001
        ts = None
    word = "Zadnji potpuni izračun"
    if not ts:   # 8.12. (review): no complete pass known (only cut ones): the rows' date, not called "potpuni"
        ts, word = max((int(r.get("updated") or 0) for r in by.values()), default=0), "Zadnji izračun"
    if not ts:
        return ""
    t = rd.zg(ts)
    return rd.raw(f'<p class="ms-sub">{word} {t.tm_mday}. {t.tm_mon}. {t.tm_year}.</p>')
