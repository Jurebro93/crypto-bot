"""First buyers and the first 30 minutes of graduations, read from Helius (10.12.2026; owner: "Kreni s preporukom za
Helius, do 1,0 M", Faza 1 and Faza 2 of the Helius plan).

  firstbuyers  (Faza 1) every graduation whose first buyers are not known (no fb_read row): getTransactionsForAddress on
               the pool, oldest first from the graduation, at most FB_PAGES pages of 100 transactions (10 credits a
               page), until FIRST_N distinct buyers are found or the first 30 minutes end. Oldest graduations first.
               Writes early_trades (the first buy of each of the first 10 buyers, side 'buy', usd NULL) and fb_read
               (src 'helius'). Before its first read it marks the pools whose first buyers the stored CoinGecko
               trades already hold (a complete sniper read with rows in early_trades) with an fb_read row (src
               'gecko'), so they are never paid for again.
  window30     (Faza 2) the whole first 30 minutes of a frozen deterministic sample (early30_sample): SAMPLE
               graduations spread evenly over every month, from those without a complete CoinGecko sniper read, plus
               CALIB that have one (to compare the two sources). Starts only after firstbuyers has passed its pilot and
               once had nothing left to read. Writes only the per-pool summary early30 (raw trades are not kept):
               top5_share and sold30_share come from deep.sniper_summary, the function that fills snipers.

Who traded: the owner of the token account whose balance of the mint changed (pre/post token balances, summed per
owner), never the fee payer. The pool's side is the account owner whose mint and SOL move against each other without
signing (the vault authority of PumpSwap, Raydium CPMM or Meteora DAMM v2) or the pool address itself. A transaction
in which someone's mint and SOL move the same way is a liquidity add or remove (the migration too) and holds no trade.
The SOL of a trade is what went into or came out of the pool, split by tokens when one transaction has several
traders on the same side; else the trader's own SOL change (lamports and WSOL).

Gates and caps, all inside the job (the sandbox has no key; the job proves itself in production):
  * per mode: PROBE_CALLS single-page reads, then a pilot of PILOT_N graduations, then the rest. The pilot stops the
    mode (kv <mode>:stage = stopped, one log line) when firstbuyers needs more than FB_MAX_CREDITS credits a
    graduation or window30 more than W30_MAX_PAGES pages a graduation, or fewer than MIN_FOUND of the graduations
    show a buyer (firstbuyers: also in each age third of the list, oldest first), or window30 reads more than
    W30_MAX_PARTIAL of them not to the window's end; it stops as soon as that verdict is certain (best_case), not only
    at its PILOT_N-th read. After the pilot the same gate is asked of every last ROLL_N reads of a run. A stopped
    mode is started again only by hand (run_longtail.py helius reset:<mode>); the reset also lets the 'empty' and
    'error' reads made before it be read once more (after the cause is fixed, nothing is deleted).
  * a pool whose own request failed (an error answer, or POOL_TRIES runs in which it failed while other pools
    answered) gets status 'error', so the list can end and window30 can start; a transient error answer (node
    behind, internal error) is treated like a network failure, never as a reason to stop a mode.
  * credits: at most NIGHT_CREDITS a night for both modes together (with the history pilot's 10k a night the plan's
    250k) and TOTAL_CREDITS[mode] in all, counted from the owner's approval (SINCE), never reset by a new Helius
    billing cycle (10.12. review: the approval was "up to 1.0 M", not 1.0 M a cycle); longtail/config.json "helius"
    may lower them, never raise them. The monthly brake (usage/heliuskocnica: slow = half, stop = nothing) scales the
    night cap. A pool is started only when its worst case (its page cap) still fits.
  * only inside the night window (ops/heavy.night_now, 01-06 Zagreb), RPS requests a second, one process at a time
    (a lock file next to survival.db). Every call is metered under the job's name (usage/meter.as_script), so the
    daily cost line shows "firstbuyers" and "window30" on their own; nothing goes through the RPC disk cache
    (wallets/rpc._rpc writes every answer to disk).
  * every pool is one short write transaction (its rows, its fb_read / early30 row, the night's ledger
    helius_spend, the pilot counters); a write that finds the file locked is kept and written later, so a paid read
    is not lost; a restart goes on where it stopped (a pool with its row is never read again).
"""
import bisect
import collections
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

from longtail import analyze as A, deep, paused, store

ZG = ZoneInfo("Europe/Zagreb")
WSOL = deep.WSOL
MODES = ("firstbuyers", "window30")
WINDOW_S = 1800           # the first 30 minutes, as deep.snipers reads them: [created, created + 30 min]
FIRST_N = deep.FIRST_N    # first buyers kept per pool
PAGE = 100                # transactions a page (10 credits)
EPS = 1e-9
FEE_SHARE = 0.05          # 10.12. (review): next to a signer that traded, a smaller leg of another wallet is a fee
MIN_AGE_S = 86400         # a graduation younger than a day is left to the CoinGecko read of the live collector
PROBE_CALLS = 3
PILOT_N = 200
FB_MAX_CREDITS = 25       # pilot gate: firstbuyers credits a graduation
W30_MAX_PARTIAL = 0.10    # pilot gate (10.12. review): window30 reads that did not reach the window's end
HEAVY_AFTER_S, HEAVY_X = 300, 2.5   # window30: when a read is judged hopeless (hopeless())
W30_MAX_PAGES = 30        # pilot gate: window30 pages a graduation
MIN_FOUND = 0.85          # pilot gate: share of graduations with at least one buyer found. 10.12. (review): a
                          # graduation almost always has a buy in its first 30 minutes; fewer means the source or the
                          # creation times are off, and the run would write final 'empty' rows
THIRD_MIN = 20            # firstbuyers: an age third of the pilot with at least this many reads is gated on its own
ROLL_N = 100              # after the pilot: the gate is asked again of every last ROLL_N reads of a run
POOL_TRIES = 3            # failures of one pool (in runs where other pools answered) before it gets status 'error'
ERR_RUN = 3               # answers with an error in a row: the run stops, and the mode too when no pool answered
# the owner's caps (10.12.): a night, both modes together (the plan's 250k a night for all its Helius jobs, less the
# history pilot's 10k a day of the same night, wallets/config.json "povijest": review 10.12.) ...
NIGHT_CREDITS = 240_000
TOTAL_CREDITS = {"firstbuyers": 260_000, "window30": 600_000}   # ... and per mode in all, from SINCE on
SINCE = "2026-12-10"      # the night key of the owner's approval; more than TOTAL_CREDITS needs a new decision
DEFAULT = {"firstbuyers": False, "window30": False, "night_credits": NIGHT_CREDITS, "total_credits": TOTAL_CREDITS,
           "rps": 3.0, "fb_pages": 2, "w30_pages": 50, "sample": 3000, "calib": 100}
LOCK_TRIES, LOCK_WAIT_S = 10, 30   # a write that found the file locked: tried again this often at the end
BRAKE_EVERY_S = 600       # the monthly brake is asked again this often during a run (the account is read every 15 min)


# ---------- settings -------------------------------------------------------------------------------------------------

def settings(cfg=None):
    """DEFAULT with longtail/config.json "helius" on top. Only a JSON true turns a mode on; a number can lower a cap
    or a page count, never raise one above the owner's caps."""
    raw = (paused._load() if cfg is None else cfg).get("helius")
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT, total_credits=dict(TOTAL_CREDITS))
    for m in MODES:
        out[m] = raw.get(m) is True

    def num(key, hi, lo=0):
        v = raw.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v:
            return min(v, hi)
        return DEFAULT[key]
    out["night_credits"] = int(num("night_credits", NIGHT_CREDITS))
    cyc = raw.get("total_credits") if isinstance(raw.get("total_credits"), dict) else {}
    for m in MODES:
        v = cyc.get(m)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
            out["total_credits"][m] = int(min(v, TOTAL_CREDITS[m]))
    out["rps"] = float(num("rps", DEFAULT["rps"], 0.1))   # 10.12. (review): the defaults are the ceilings
    out["fb_pages"] = int(num("fb_pages", DEFAULT["fb_pages"], 1))
    out["w30_pages"] = int(num("w30_pages", DEFAULT["w30_pages"], 1))
    out["sample"] = int(num("sample", DEFAULT["sample"], 0))
    out["calib"] = int(num("calib", DEFAULT["calib"], 0))
    return out


def conf(cfg=None):
    """settings() of a whole config ({"helius": {...}}) or of its "helius" block alone (the tests pass that)."""
    return settings(cfg) if cfg is None or "helius" in cfg else settings({"helius": cfg})


def night_key(now=None):
    """The night a credit belongs to: the Zagreb date (01-06 CET lies inside one date)."""
    return datetime.fromtimestamp(now if now is not None else time.time(), ZG).date().isoformat()


def _night_now():
    from ops import heavy
    return heavy.night_now()


def _brake(now):
    """1.0 / 0.5 / 0.0 from the monthly Helius brake (usage/heliuskocnica); 1.0 when it cannot be read."""
    try:
        from usage import heliuskocnica
        return heliuskocnica.factor(now)
    except Exception:  # noqa: BLE001
        return 1.0


# ---------- what a transaction says ----------------------------------------------------------------------------------

def _amount(b):
    ui = b.get("uiTokenAmount") or {}
    try:
        return int(ui.get("amount") or 0) / 10 ** int(ui.get("decimals") or 0)
    except (TypeError, ValueError):
        return 0.0


def legs(tx, mint, pool=None):
    """One raw jsonParsed transaction -> [(wallet, side, tokens, sol)] for `mint`: wallet = the owner of the token
    account whose balance changed (never the fee payer), side 'buy' / 'sell', sol = SOL into / out of the pool for it
    (None when no SOL leg can be told). [] for a failed transaction and for a liquidity add / remove (the migration).
    10.12. (review): when a signer traded the mint, another wallet's leg counts only on the signer's side and from
    FEE_SHARE of the largest leg (a platform or referral fee taken in the mint is not a buyer); a buyer who wrapped
    more SOL than the trade took (its WSOL up, its lamports down more) is a buyer, not a liquidity add."""
    meta = tx.get("meta") or {}
    if meta.get("err"):
        return []
    raw = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
    keys = [k.get("pubkey") if isinstance(k, dict) else k for k in raw]
    signers = {k.get("pubkey") for k in raw if isinstance(k, dict) and k.get("signer")}
    if not signers and keys:
        signers = {keys[0]}
    tok, quote = {}, {}
    for sign, side in ((-1, "preTokenBalances"), (1, "postTokenBalances")):
        for b in meta.get(side) or []:
            o, m = b.get("owner"), b.get("mint")
            if not o or m not in (mint, WSOL):
                continue
            d = tok if m == mint else quote
            d[o] = d.get(o, 0.0) + sign * _amount(b)
    pre, post = meta.get("preBalances") or [], meta.get("postBalances") or []
    lam = {}
    for i, k in enumerate(keys):
        if k and i < len(pre) and i < len(post):
            lam[k] = lam.get(k, 0.0) + (post[i] - pre[i]) / 1e9

    def own_sol(o):                # WSOL and lamports of one owner
        return quote.get(o, 0.0) + lam.get(o, 0.0)
    moved = {o: d for o, d in tok.items() if abs(d) > EPS}
    if not moved:
        return []
    for o, d in moved.items():     # mint and SOL the same way: liquidity in or out, not a trade
        q, t = quote.get(o, 0.0), own_sol(o)
        if abs(q) > EPS and (q > 0) == (d > 0) and not (abs(t) > EPS and (t > 0) != (d > 0)):
            return []
    pool_side = {o for o, d in moved.items()
                 if o == pool or (o not in signers and abs(quote.get(o, 0.0)) > EPS and (quote[o] > 0) != (d > 0))}
    traders = {o: d for o, d in moved.items() if o not in pool_side}
    signed = {d > 0 for o, d in traders.items() if o in signers}
    if signed:                     # a signer traded: other wallets' legs only on its side and above a fee's size
        big = max(abs(d) for d in traders.values())
        traders = {o: d for o, d in traders.items()
                   if o in signers or ((d > 0) in signed and abs(d) >= FEE_SHARE * big)}
    if not traders:
        return []
    pool_q = sum(quote.get(o, 0.0) for o in pool_side)          # > 0: SOL went into the pool (a buy)
    sides = {d > 0 for d in traders.values()}
    out = []
    if len(sides) == 1 and abs(pool_q) > EPS and (pool_q > 0) == next(iter(sides)):
        total = sum(abs(d) for d in traders.values())
        for o, d in traders.items():
            out.append((o, "buy" if d > 0 else "sell", abs(d), round(abs(pool_q) * abs(d) / total, 9)))
        return out
    for o, d in traders.items():   # several sides in one transaction, or no pool leg: the trader's own SOL change
        sol = own_sol(o)
        if o not in signers and abs(sol) <= EPS:
            continue               # a wallet that did not sign and moved no SOL: a transfer leg, not a trade
        amt = -sol if d > 0 else sol
        out.append((o, "buy" if d > 0 else "sell", abs(d), round(amt, 9) if amt > EPS else None))
    return out


def trades_of(txs, mint, pool, created):
    """Raw transactions (oldest first) -> trades (tx, wallet, ts, side, volume, sol, tokens) inside the window, in the
    order given; volume = the SOL (0.0 when unknown), the column deep.sniper_summary weighs buyers by."""
    out = []
    for tx in txs or []:
        ts = tx.get("blockTime")
        if ts is None or not created <= ts <= created + WINDOW_S:
            continue
        try:
            sig = ((tx.get("transaction") or {}).get("signatures") or [None])[0]
            got = legs(tx, mint, pool)
        except (AttributeError, TypeError, ValueError, IndexError, KeyError):
            continue           # a transaction in a shape this parser does not know holds no trade for us
        for wallet, side, tokens, sol in got:
            out.append((sig, wallet, int(ts), side, sol or 0.0, sol, tokens))
    return out


# ---------- Helius, without the disk cache ---------------------------------------------------------------------------

class Helius:
    """getTransactionsForAddress pages of one pool, oldest first, inside a blockTime window. Through wallets/rpc.post
    (rpc._send: the process limiter, 429 / 5xx back-off, the usage meter of event_calendar/http; the key and the URL
    are built there) but never rpc._rpc, which writes every answer to disk; at most `rps` requests a second of its
    own."""

    def __init__(self, rps=3.0):
        from wallets import rpc
        self.rpc = rpc
        self.limit = rpc.Limiter(rps)
        self.calls = 0

    @staticmethod
    def has_key():
        """10.12. (review): the key itself stays in wallets/rpc (rpc.post builds the URL); nothing here holds it."""
        from wallets import rpc
        return rpc.has_key()

    def __call__(self, pool, since_ts, until_ts, token=None):
        """One page -> (transactions, next pagination token or None)."""
        flt = {"status": "succeeded", "tokenAccounts": "balanceChanged",
               "blockTime": {"gt": int(since_ts), "lte": int(until_ts)}}
        opts = {"transactionDetails": "full", "encoding": "jsonParsed", "maxSupportedTransactionVersion": 1,
                "limit": PAGE, "sortOrder": "asc", "filters": flt}
        if token:
            opts["paginationToken"] = token
        self.limit.wait()
        self.calls += 1
        data = self.rpc.post("getTransactionsForAddress", [pool, opts])
        if "error" in data:
            err = data["error"] if isinstance(data["error"], dict) else {}
            raise AnswerError(f"Helius getTransactionsForAddress: {data['error']}"[:300], code=err.get("code"))
        res = data.get("result") or {}
        return res.get("data") or [], res.get("paginationToken")


class AnswerError(RuntimeError):
    """Helius answered, with an error for this request (not a transport failure). 10.12. (review): `transient` when
    its JSON-RPC code says the node could not serve it now (internal error, node behind, ...): such an answer is
    treated like a transport failure (tried again later), never as a reason to stop a mode. A request the method or
    the plan refuses (DEFINITIVE codes, or such words in the message), and an answer without a code, are definitive."""

    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code

    @property
    def transient(self):
        if not isinstance(self.code, int) or self.code in DEFINITIVE:
            return False
        return not REFUSED.search(str(self))


DEFINITIVE = (-32600, -32601, -32602)   # invalid request, method not found, invalid params
REFUSED = re.compile(r"\b(plan|upgrade|not allowed|not available|not supported|forbidden|unauthori[sz]ed|api key)\b",
                     re.I)


def error_kind(e):
    """'answer' (Helius refused this request for good), 'transient' (no usable answer now: network, 429 / 5xx after
    the back-off, a body that is not JSON, a transient error code) or None (not a Helius failure: raise it)."""
    if isinstance(e, AnswerError):
        return "transient" if e.transient else "answer"
    if isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500 and e.code not in (408, 429):
        return "answer"     # 401 / 403 / 404: the key, the plan or the method, not the network
    if isinstance(e, (urllib.error.URLError, OSError, ValueError, RuntimeError)):
        return "transient"
    return None


def credits_for(n_tx):
    return max(10, -(-int(n_tx) // PAGE) * 10)


def hopeless(created, prev_last, last, pages, max_pages):
    """10.12. (review): True when a window30 read cannot reach the window's end inside its page cap, judged only after
    the opening burst (HEAVY_AFTER_S of the window read): at the pace of the latest page the rest of the window needs
    more than HEAVY_X times the pages left. The burst right after the graduation is the busiest part of the window,
    so the pace of a later page is the honest one; the margin keeps a pool whose trading slows down being read."""
    if last is None or prev_last is None or last - created < HEAVY_AFTER_S:
        return False
    need = (created + WINDOW_S - last) / max(1, last - prev_last)
    return need > HEAVY_X * (max_pages - pages)


def read_pool(fetch, mode, pool, mint, created, max_pages):
    """Read one pool -> {pool, status, pages, credits, ...}. firstbuyers stops at FIRST_N buyers; window30 reads to the
    window's end. status: ok (done: 10 buyers or the window's end; window30: the window's end), empty (the window ended
    without a buyer), partial (the page cap came first; window30 also when hopeless() says the cap would come first:
    r["heavy"]). Raises what fetch raises (nothing is stored then)."""
    pages = credits = 0
    token, txs, trades, out_window, ended, heavy, last = None, [], [], 0, False, False, None
    while pages < max_pages:
        data, token = fetch(pool, created - 1, created + WINDOW_S, token)
        pages += 1
        credits += credits_for(len(data))
        out_window += sum(1 for tx in data if not (created - 1 < (tx.get("blockTime") or 0) <= created + WINDOW_S))
        got = trades_of(data, mint, pool, created)
        trades += got
        if not token or not data:
            ended = True
            break
        if mode == "firstbuyers" and len(deep.first_buys(trades)) >= FIRST_N:
            break
        prev_last, last = last, max((tx.get("blockTime") or 0 for tx in data), default=None)
        if mode == "window30" and hopeless(created, prev_last, last, pages, max_pages):
            heavy = True
            break
    r = {"pool": pool, "pages": pages, "credits": credits, "out_window": out_window, "heavy": heavy}
    buyers = {t[1] for t in trades if t[3] == "buy"}
    r["found"] = bool(buyers)
    if mode == "firstbuyers":
        fb = deep.first_buys(trades)
        r["rows"] = [(pool, t[0], t[1], t[2], "buy", None, t[5], t[6]) for t in fb]
        r["n"] = len(fb)
        r["status"] = "ok" if len(fb) >= FIRST_N or (ended and fb) else ("empty" if ended else "partial")
        return r
    n_tr, n_buyers, _b5, top5, sold = deep.sniper_summary(trades, created)
    last = max((t[2] for t in trades), default=created)
    r.update(status="ok" if ended else "partial", window_s=WINDOW_S if ended else int(last - created),
             n_buys=sum(1 for t in trades if t[3] == "buy"), n_sells=sum(1 for t in trades if t[3] == "sell"),
             n_buyers=n_buyers, top5=top5, sold=sold, n=n_buyers)
    return r


# ---------- what is due ----------------------------------------------------------------------------------------------

def _grad(a):
    """SQL: pool alias `a` has a graduation-sized FDV, as longtail/lt2.fates tests it (analyze.is_grad of fdv0, or of
    price0 x 1e9 when fdv0 is missing). 10.12. (review): dust and oversized pools are not read."""
    return (f"COALESCE(NULLIF({a}.fdv0, 0), {a}.price0 * 1e9) BETWEEN {A.MIN_GRAD_FDV:.0f} AND "
            f"{A.MAX_GRAD_FDV:.0f}")


def _seen(a):
    return (f"(EXISTS (SELECT 1 FROM candles c WHERE c.pool = {a}.pool) OR "
            f"EXISTS (SELECT 1 FROM obs o WHERE o.pool = {a}.pool))")


def _universe_sql(extra=""):
    """The tracker's graduations as the hackathon analysis counts them (longtail/lt2.fates): a launchpad pool with a
    creation time, a graduation-sized FDV and candles or readings, the earliest such pool of its token, older than
    MIN_AGE_S."""
    return ("SELECT p.pool, p.token, p.created_ts FROM pools p WHERE p.launchpad IS NOT NULL AND p.launchpad != '' "
            "AND p.created_ts IS NOT NULL AND p.created_ts <= :young AND p.token IS NOT NULL AND p.token != '' "
            f"AND {_grad('p')} AND {_seen('p')} "
            "AND NOT EXISTS (SELECT 1 FROM pools q WHERE q.token = p.token AND q.created_ts < p.created_ts "
            f"AND {_grad('q')} AND {_seen('q')}) " + extra)


def reread_before(con, mode):
    """The time of the last reset of `mode` by hand: its Helius 'empty' and 'error' reads made before it are due
    again, once (a read after it replaces the row). 0 = none."""
    try:
        return int(store.kv_get(con, f"{mode}:reread_before") or 0)
    except ValueError:
        return 0


def fb_due(con, now, limit=None):
    """[(pool, mint, created)] of graduations without first buyers (no fb_read row, or a Helius 'empty' / 'error'
    row older than the last reset), oldest first."""
    sql = _universe_sql("AND NOT EXISTS (SELECT 1 FROM fb_read f WHERE f.pool = p.pool AND NOT (f.src = 'helius' AND "
                        "f.status IN ('empty', 'error') AND f.read_ts < :before)) ORDER BY p.created_ts ASC")
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    return [tuple(r) for r in con.execute(sql, {"young": int(now - MIN_AGE_S),
                                                "before": reread_before(con, "firstbuyers")}).fetchall()]


RANGE_ROWS = 200_000   # rowids per query of the scan of early_trades (each query holds the read for a moment only)


def mark_stored(con, now=None, log=print):
    """Once (kv firstbuyers:stored = 1): an fb_read row (src 'gecko') for every pool whose first buyers early_trades
    already holds, i.e. a sniper read that reached back to the graduation (snipers.complete = 1) and stored its trades
    (before the 8.12. pause), or found no trade at all in the window. n = its distinct buyers, at most FIRST_N. The
    table is read in rowid ranges; no Helius call. Returns the rows written (0 when it ran before)."""
    if store.kv_get(con, "firstbuyers:stored") == "1":
        return 0
    now = int(now if now is not None else time.time())
    complete = {r[0]: r[1] for r in con.execute("SELECT pool, n_trades FROM snipers WHERE complete = 1")}
    top = con.execute("SELECT MAX(rowid) FROM early_trades").fetchone()[0] or 0
    seen, buyers, lo = set(), {}, 0
    while lo < top:
        for pool, wallet, side in con.execute("SELECT pool, wallet, side FROM early_trades WHERE rowid > ? AND "
                                              "rowid <= ?", (lo, lo + RANGE_ROWS)):
            if pool not in complete:
                continue
            seen.add(pool)
            if side == "buy" and wallet:
                b = buyers.setdefault(pool, set())
                if len(b) < FIRST_N:
                    b.add(wallet)
        lo += RANGE_ROWS
    rows = []
    for pool, n_trades in complete.items():
        if pool in seen:
            n = len(buyers.get(pool, ()))
            rows.append((pool, "gecko", "ok" if n else "empty", n, None, 0, now))
        elif not n_trades:
            rows.append((pool, "gecko", "empty", 0, None, 0, now))
    done = 0
    for i in range(0, len(rows), 500):
        con.executemany("INSERT OR IGNORE INTO fb_read VALUES (?,?,?,?,?,?,?)", rows[i:i + 500])
        con.commit()
        done += len(rows[i:i + 500])
    store.kv_set(con, "firstbuyers:stored", "1")
    log(f"helius firstbuyers: {done} graduations already had their first buyers in the stored CoinGecko trades "
        "(marked, never read again)")
    return done


def _rank(pool):
    return hashlib.sha256(pool.encode()).hexdigest()


def _month(ts):
    return time.strftime("%Y-%m", time.gmtime(int(ts)))


def spread(by_month, total):
    """{month: [pools, best first]} -> the pools taken: `total` split as evenly as the months allow (a month with
    fewer pools gives its share to the others), the first ones of each month."""
    left, take = int(total), {}
    open_ = sorted(m for m, ps in by_month.items() if ps)
    while left > 0 and open_:
        share = max(1, left // len(open_))
        nxt = []
        for m in open_:
            have = take.get(m, 0)
            k = min(share, len(by_month[m]) - have, left)
            take[m] = have + k
            left -= k
            if take[m] < len(by_month[m]):
                nxt.append(m)
            if left <= 0:
                break
        open_ = nxt
    return [p for m in sorted(take) for p in by_month[m][:take[m]]]


def ensure_sample(con, now, cfg, log=print):
    """early30_sample, picked once (the table already holds it: nothing changes). From the graduations without a
    complete CoinGecko sniper read: cfg sample - cfg calib, spread evenly over the months of creation (UTC), lowest
    sha256 of the pool address first in each month; plus cfg calib graduations that have a complete sniper read with
    trades (lowest sha256), to compare the two sources on the same pools. Returns the sample's size."""
    have = con.execute("SELECT COUNT(*) FROM early30_sample").fetchone()[0]
    if have:
        return have
    uni = con.execute(_universe_sql(), {"young": int(now - MIN_AGE_S)}).fetchall()
    snip = {r[0]: r[1] for r in con.execute("SELECT pool, n_trades FROM snipers WHERE complete = 1")}
    calib = sorted((r[0] for r in uni if (snip.get(r[0]) or 0) > 0), key=_rank)[:cfg["calib"]]
    by_month = {}
    for pool, _mint, created in uni:
        if pool not in snip:
            by_month.setdefault(_month(created), []).append(pool)
    for m in by_month:
        by_month[m].sort(key=_rank)
    picked = spread(by_month, max(0, cfg["sample"] - len(calib)))
    created = {r[0]: r[2] for r in uni}
    rows = [(p, _month(created[p]), "month", int(now)) for p in picked]
    rows += [(p, _month(created[p]), "calib", int(now)) for p in calib]
    con.executemany("INSERT OR IGNORE INTO early30_sample VALUES (?,?,?,?)", rows)
    con.commit()
    log(f"helius window30: sample picked: {len(picked)} graduations over {len(by_month)} months, {len(calib)} to "
        "compare with CoinGecko's sniper reads")
    return len(rows)


def w30_due(con):
    """[(pool, mint, created)] of the sample without an early30 row, in sha256 order (every month from the start)."""
    rows = con.execute("SELECT s.pool, p.token, p.created_ts FROM early30_sample s JOIN pools p ON p.pool = s.pool "
                       "WHERE NOT EXISTS (SELECT 1 FROM early30 e WHERE e.pool = s.pool AND NOT (e.status = 'error' "
                       "AND e.read_ts < ?))", (reread_before(con, "window30"),)).fetchall()
    return sorted((tuple(r) for r in rows), key=lambda r: _rank(r[0]))


# ---------- state, ledger, writes ------------------------------------------------------------------------------------

def stage(con, mode):
    return store.kv_get(con, f"{mode}:stage") or "probe"


def pilot(con, mode):
    try:
        return json.loads(store.kv_get(con, f"{mode}:pilot") or "{}") or {}
    except ValueError:
        return {}


def spent(con, night=None, job=None, since=None):
    sql, args = "SELECT COALESCE(SUM(credits), 0) FROM helius_spend WHERE 1=1", []
    if night is not None:
        sql, args = sql + " AND night = ?", args + [night]
    if since is not None:
        sql, args = sql + " AND night >= ?", args + [since]
    if job is not None:
        sql, args = sql + " AND job = ?", args + [job]
    return int(con.execute(sql, args).fetchone()[0] or 0)


class Writer:
    """The job's writes, each in one short transaction. A write that finds the file locked (the collector is
    committing) is kept in order and tried again before the next one, so a paid read is never lost."""

    def __init__(self, con, log=print, sleep=time.sleep):
        self.con, self.log, self.sleep = con, log, sleep
        self.pending = []
        self.said = False

    def put(self, fn):
        self.pending.append(fn)
        return self.flush()

    def flush(self):
        while self.pending:
            try:
                self.pending[0](self.con)
                self.con.commit()
            except sqlite3.OperationalError as e:
                try:
                    self.con.rollback()
                except sqlite3.Error:
                    pass
                if "locked" not in str(e) and "busy" not in str(e):
                    raise
                if not self.said:
                    self.said = True
                    self.log(f"helius: survival.db busy ({e}); the read is kept and written with the next one")
                return False
            self.pending.pop(0)
        return True

    def close(self):
        for _ in range(LOCK_TRIES):
            if self.flush():
                return True
            self.sleep(LOCK_WAIT_S)
        self.log(f"helius: {len(self.pending)} reads could not be written (survival.db stayed locked)")
        return False


def _book(con, night, mode, credits, calls, pools):
    con.execute("INSERT INTO helius_spend VALUES (?,?,?,?,?) ON CONFLICT (night, job) DO UPDATE SET "
                "credits = credits + excluded.credits, calls = calls + excluded.calls, pools = pools + excluded.pools",
                (night, mode, int(credits), int(calls), int(pools)))


def _store_fn(mode, r, night, now, st, pilot_add=None):
    """A function that writes one pool's read (and its credits, and the pilot's counters) on a connection."""
    def go(con):
        if mode == "firstbuyers":
            if r["rows"]:
                con.executemany("INSERT OR IGNORE INTO early_trades VALUES (?,?,?,?,?,?,?,?)", r["rows"])
            con.execute("INSERT OR REPLACE INTO fb_read VALUES (?,?,?,?,?,?,?)",
                        (r["pool"], "helius", r["status"], r["n"], r["pages"], r["credits"], int(now)))
        else:
            con.execute("INSERT OR REPLACE INTO early30 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (r["pool"], "helius", r["status"], r.get("window_s"), r.get("n_buys"), r.get("n_sells"),
                         r.get("n_buyers"), r.get("top5"), r.get("sold"), r["pages"], r["credits"], int(now)))
        _book(con, night, mode, r["credits"], r["pages"], 1)
        if pilot_add is not None:
            p = pilot(con, mode)
            for k, v in pilot_add.items():
                p[k] = p.get(k, 0) + v
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"{mode}:pilot", json.dumps(p)))
        if st is not None:
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"{mode}:stage", st))
    return go


def gate(mode, p, what="pilot"):
    """(passed, one line) for the counters p = {n, credits, pages, found, partial, n0..n2, found0..found2} of the
    pilot (or of the last ROLL_N reads of a run: what)."""
    n = p.get("n", 0) or 0
    if not n:
        return False, f"{mode}: {what} without a graduation read"
    cpg, ppg, share = p.get("credits", 0) / n, p.get("pages", 0) / n, p.get("found", 0) / n
    ok = share >= MIN_FOUND
    if mode == "firstbuyers":
        ok = ok and cpg <= FB_MAX_CREDITS
        line = f"{cpg:.1f} credits a graduation (limit {FB_MAX_CREDITS})"
        thirds = []
        for k in range(3):       # the run goes oldest first: a part of the list the source cannot read must show here
            nk = p.get(f"n{k}", 0) or 0
            if nk >= THIRD_MIN:
                sk = (p.get(f"found{k}", 0) or 0) / nk
                thirds.append(f"{sk:.0%}")
                ok = ok and sk >= MIN_FOUND
        if thirds:
            line += ", by age third (oldest first) " + " / ".join(thirds) + " with a buyer"
    else:
        part = (p.get("partial", 0) or 0) / n
        ok = ok and ppg <= W30_MAX_PAGES and part <= W30_MAX_PARTIAL
        line = (f"{ppg:.1f} pages a graduation (limit {W30_MAX_PAGES}), {part:.0%} not read to the window's end "
                f"(limit {W30_MAX_PARTIAL:.0%})")
    return ok, (f"{mode}: {what} {'passed' if ok else 'STOPPED'}: {line}, {share:.0%} of the graduations with a buyer "
                f"(limit {MIN_FOUND:.0%}), n={n}")


def best_case(mode, p, total=PILOT_N):
    """The pilot counters p as they would stand after `total` reads if every read still to come were the best one
    (one page, 10 credits, a buyer found, read to the window's end). Each age third gets all of them when it is gated
    already (a third under THIRD_MIN is left as it is: it may stay ungated), so gate() of this passes whenever the
    real verdict still can: a False is final. None when there is nothing to judge (no read yet, or none left)."""
    n = p.get("n", 0) or 0
    rest = total - n
    if not n or rest <= 0:
        return None
    out = dict(p, n=total, found=(p.get("found", 0) or 0) + rest, pages=(p.get("pages", 0) or 0) + rest,
               credits=(p.get("credits", 0) or 0) + 10 * rest)
    if mode == "firstbuyers":
        for k in range(3):
            if (p.get(f"n{k}", 0) or 0) >= THIRD_MIN:
                out[f"n{k}"] = p[f"n{k}"] + rest
                out[f"found{k}"] = (p.get(f"found{k}", 0) or 0) + rest
    return out


def _counts(mode, r, created=None, cuts=None):
    """One read's gate counters (gate()); cuts = the creation times that split the pilot's list into age thirds."""
    out = {"n": 1, "credits": r["credits"], "pages": r["pages"], "found": int(r["found"]),
           "partial": int(r["status"] == "partial")}
    if mode == "firstbuyers" and cuts:
        k = bisect.bisect_right(cuts, created or 0)
        out[f"n{k}"], out[f"found{k}"] = 1, int(r["found"])
    return out


def _fails(con, mode):
    """{pool: failures} of the pools whose reads failed while others answered (kv <mode>:fails)."""
    try:
        f = json.loads(store.kv_get(con, f"{mode}:fails") or "{}")
        return f if isinstance(f, dict) else {}
    except ValueError:
        return {}


# ---------- the run --------------------------------------------------------------------------------------------------

class Run:
    """One night run (firstbuyers first, then window30). fetch(pool, since, until, token) -> (txs, next token) is the
    Helius page reader (Helius() in production, a fake in the tests)."""

    def __init__(self, con, fetch, cfg=None, log=print, now_fn=time.time, night_fn=None, brake_fn=None,
                 sleep=time.sleep, limit=None):
        self.con, self.fetch, self.log, self.now_fn = con, fetch, log, now_fn
        self.cfg = conf(cfg)
        self.night_fn = night_fn or _night_now
        self.brake_fn = brake_fn or _brake
        self.w = Writer(con, log, sleep)
        self.limit = limit             # pools a mode may read in this run (by hand)
        self.st = {}                   # the stage of each mode as this run wrote it (the write may still be pending)
        self.done = set()              # pools stored in this run (their rows may still wait for a locked file)
        now = now_fn()
        self.night = night_key(now)
        self.night_cap = int(self.cfg["night_credits"] * self.brake_fn(now))
        self.brake_t = now
        self.used_night = spent(con, night=self.night)
        self.used_total = {m: spent(con, job=m, since=SINCE) for m in MODES}
        self.stats = {m: {"pools": 0, "credits": 0, "found": 0} for m in MODES}
        self.roll = {m: collections.deque(maxlen=ROLL_N) for m in MODES}   # the gate counters of the last reads
        self.fails = {}                # {mode: {pool: failures}} as this run keeps it (kv <mode>:fails)

    # -- state ------------------------------------------------------------------------------------------------------
    def stage(self, mode):
        return self.st.get(mode) or stage(self.con, mode)

    def set_stage(self, mode, st, reason=None):
        self.st[mode] = st
        rows = [(f"{mode}:stage", st)] + ([(f"{mode}:stop_reason", reason)] if reason is not None else [])
        self.w.put(lambda con: con.executemany("INSERT OR REPLACE INTO kv VALUES (?,?)", rows))

    def kv(self, key, value):
        self.w.put(lambda con: con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, str(value))))

    # -- money ------------------------------------------------------------------------------------------------------
    def _paid(self, mode, credits):
        self.used_night += credits
        self.used_total[mode] += credits
        self.stats[mode]["credits"] += credits

    def why_not(self, mode, worst):
        """None when a read that costs at most `worst` credits may start now, else why not."""
        now = self.now_fn()
        if now - self.brake_t >= BRAKE_EVERY_S:     # a long night run sees the brake that the month reaches meanwhile
            self.brake_t = now
            self.night_cap = min(self.night_cap, int(self.cfg["night_credits"] * self.brake_fn(now)))
        if not self.night_fn():
            return "the night window (01-06 Zagreb) is over"
        if self.night_cap <= 0:
            return "the monthly Helius brake says stop"
        if self.night_cap - self.used_night < worst:
            return f"tonight's cap reached ({self.used_night:,}/{self.night_cap:,} credits)"
        if self.cfg["total_credits"][mode] - self.used_total[mode] < worst:
            return (f"the total cap of {mode} reached ({self.used_total[mode]:,}/{self.cfg['total_credits'][mode]:,} "
                    f"credits since {SINCE}; more needs the owner)")
        if self.limit is not None and self.stats[mode]["pools"] >= self.limit:
            return f"--limit {self.limit} reached"
        return None

    # -- one pool ---------------------------------------------------------------------------------------------------
    def read(self, mode, pool, mint, created, pages):
        """(result, None) or (None, (kind, error)); kind 'answer' = Helius refused this request for good (error_kind),
        'transient' = it answered with an error that says "not now", 'transport' = no usable answer (network, 429 /
        5xx after the back-off, a body that is not JSON)."""
        got = []

        def fetch(*a):
            try:
                data, token = self.fetch(*a)
            except AnswerError:
                # 10.12. (review): Helius answered (HTTP 200) with an error; the usage meter books that answer as
                # an empty page (10 credits), so the caps count it too and the two ledgers agree
                got.append(credits_for(0))
                raise
            got.append(credits_for(len(data or [])))
            return data, token
        try:
            return read_pool(fetch, mode, pool, mint, created, pages), None
        except Exception as e:  # noqa: BLE001
            if got:    # pages answered before the failure were paid: they count against the caps
                night, credits = self.night, sum(got)
                self.w.put(lambda con: _book(con, night, mode, credits, len(got), 0))
                self._paid(mode, credits)
            kind = error_kind(e)
            if kind is None:
                raise
            if kind == "transient" and not isinstance(e, AnswerError):
                kind = "transport"
            return None, (kind, e)

    def store(self, mode, r, pilot_add=None):
        self.done.add((mode, r["pool"]))
        self.w.put(_store_fn(mode, r, self.night, self.now_fn(), None, pilot_add))
        f = self.fails.get(mode)
        if f and f.pop(r["pool"], None) is not None:
            self.kv(f"{mode}:fails", json.dumps(f))
        self._paid(mode, r["credits"])
        self.stats[mode]["pools"] += 1
        self.stats[mode]["found"] += int(r["found"])

    # -- one mode ---------------------------------------------------------------------------------------------------
    def due(self, mode):
        """The pools this mode reads next ([(pool, mint, created)]), or None while window30 waits for firstbuyers.
        Raises sqlite3.OperationalError when the one-time marking or the sample could not be written (locked)."""
        now = self.now_fn()
        if mode == "firstbuyers":
            mark_stored(self.con, now, self.log)
            due = fb_due(self.con, now)
        else:
            if self.stage("firstbuyers") != "run" or store.kv_get(self.con, "firstbuyers:done") != "1":
                return None
            ensure_sample(self.con, now, self.cfg, self.log)
            due = w30_due(self.con)
        return [d for d in due if (mode, d[0]) not in self.done]

    def mode(self, mode):
        """Probe, pilot or run of one mode until its list, a cap, the night or errors stop it. Returns why it stopped
        (a short phrase)."""
        st = self.stage(mode)
        if st == "stopped":
            return "stopped (" + (store.kv_get(self.con, f"{mode}:stop_reason") or "?") + ")"
        pages = self.cfg["fb_pages"] if mode == "firstbuyers" else self.cfg["w30_pages"]
        why = self.why_not(mode, 10 if st == "probe" else pages * 10)
        if why:            # before the list: a run after tonight's cap ends without a query
            return why
        try:
            due = self.due(mode)
        except sqlite3.OperationalError as e:
            self.con.rollback()
            return f"survival.db busy before the list ({e}); tried again at the next run"
        if due is None:
            return "waits for firstbuyers (its pilot and its list)"
        if not due:
            return self._empty(mode, st)
        self.fails[mode] = _fails(self.con, mode)
        if st == "probe":
            why = self._probe(mode, due)
            if why:
                return why
            due = self.due(mode)
            st = self.stage(mode)
        cuts = None
        if st == "pilot" and mode == "firstbuyers":
            cuts = self._cuts(mode, due)
            due = spread_first(due, PILOT_N - (pilot(self.con, mode).get("n") or 0))
        errs, held = 0, []
        for pool, mint, created in due:
            why = self.why_not(mode, pages * 10)
            if why:
                return why
            r, err = self.read(mode, pool, mint, created, pages)
            if err:
                errs += 1
                held.append((pool, err[0]))
                self.log(f"helius {mode}: {pool[:8]}: {err[0]}: {type(err[1]).__name__}: {str(err[1])[:160]}")
                if errs >= ERR_RUN:
                    if all(k == "answer" for _p, k in held[-ERR_RUN:]) and not self.stats[mode]["pools"]:
                        self.set_stage(mode, "stopped", f"{ERR_RUN} error answers in a row before any read")
                        return f"stopped: {ERR_RUN} error answers in a row before any read"
                    return f"{ERR_RUN} errors in a row ({err[0]}); tried again at the next run"
                continue
            self._settle(mode, held, True)    # failures, then a good answer: those pools' own requests failed
            errs, held = 0, []
            st = self.stage(mode)
            counts = _counts(mode, r, created, cuts)
            self.store(mode, r, counts if st == "pilot" else None)
            if st == "pilot" and not self.w.pending:
                p = pilot(self.con, mode)
                if (p.get("n") or 0) >= PILOT_N:
                    if not self.judge(mode):
                        return "stopped by its pilot"
                elif self._doomed(mode, p):
                    return "stopped by its pilot (it could no longer pass)"
            elif st == "run" and not self._steady(mode, counts):
                return "stopped by its gate on the last reads"
        self._settle(mode, held, bool(self.stats[mode]["pools"]))
        return self._empty(mode, self.stage(mode), checked=False)

    def _settle(self, mode, held, answered):
        """The pools whose reads failed in this run, once it is known whether other pools answered (answered): an
        error answer then gets status 'error'; a transient failure is counted when others answered or the pool had
        failed so before (not a Helius outage then), and the POOL_TRIES-th gets status 'error', so the list can end
        and window30 can start (10.12. review)."""
        f = self.fails.setdefault(mode, {})
        changed = False
        for pool, kind in held:
            if not answered and (kind == "answer" or not f.get(pool)):
                continue
            changed = True
            if kind != "answer":
                f[pool] = f.get(pool, 0) + 1
                if f[pool] < POOL_TRIES:
                    continue
                f.pop(pool)
                self.log(f"helius {mode}: {pool[:8]}: failed in {POOL_TRIES} runs while others answered; status error")
            self.done.add((mode, pool))
            self.w.put(_store_fn(mode, {"pool": pool, "status": "error", "rows": [], "n": 0, "pages": 0,
                                        "credits": 0}, self.night, self.now_fn(), None))
        if changed:
            self.kv(f"{mode}:fails", json.dumps(f))

    def _cuts(self, mode, due):
        """The creation times that split the pilot's list (oldest first) into thirds, fixed when the pilot starts."""
        p = pilot(self.con, mode)
        if isinstance(p.get("cuts"), list):
            return p["cuts"]
        ts = sorted(c for _p, _m, c in due)
        cuts = [ts[len(ts) // 3], ts[2 * len(ts) // 3]] if len(ts) >= 3 else []

        def go(con):
            q = pilot(con, mode)
            q.setdefault("cuts", cuts)
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"{mode}:pilot", json.dumps(q)))
        self.w.put(go)
        return cuts

    def _steady(self, mode, counts):
        """After the pilot: the gate of the last ROLL_N reads of this run. False (and the mode stopped) when it fails:
        a part of the list the source cannot read, or that costs more than the pilot did."""
        self.roll[mode].append(counts)
        if len(self.roll[mode]) < ROLL_N:
            return True
        tot = {}
        for c in self.roll[mode]:
            for k, v in c.items():
                tot[k] = tot.get(k, 0) + v
        ok, line = gate(mode, tot, f"last {ROLL_N} reads")
        if not ok:
            self.log("helius " + line)
            self.set_stage(mode, "stopped", line)
        return ok

    def _empty(self, mode, st, checked=True):
        """The list is done: firstbuyers notes it (window30 may start); a pilot that ran out of pools is judged on
        what it read (at least 20)."""
        if st == "pilot" and not self.w.pending and (pilot(self.con, mode).get("n") or 0) >= 20:
            if not self.judge(mode):
                return "stopped by its pilot"
            st = "run"
        if mode == "firstbuyers" and st == "run" and (checked or not self._left(mode)):
            if store.kv_get(self.con, "firstbuyers:done") != "1":
                self.kv("firstbuyers:done", "1")
                self.log("helius firstbuyers: every graduation older than a day has its first buyers; window30 may "
                         "start")
        return "nothing due" if checked else "list done"

    def _left(self, mode):
        try:
            return bool(self.due(mode))
        except sqlite3.OperationalError:
            self.con.rollback()
            return True

    def _doomed(self, mode, p):
        """10.12. (review): True (and the mode stopped, as judge() stops it) when the pilot's verdict at PILOT_N reads
        can no longer be 'passed' whatever its remaining reads give (best_case), so no credit is paid for a pilot
        whose outcome is already known (window30: a third of busy pools that end 'partial' was certain at read ~60,
        and the next ~140 reads cost tens of thousands of credits)."""
        best = best_case(mode, p)
        if best is None or gate(mode, best)[0]:
            return False
        _ok, line = gate(mode, p)
        line = line.replace("pilot STOPPED:", f"pilot STOPPED after {p.get('n') or 0} of {PILOT_N} reads (it could no "
                            "longer pass):", 1)
        self.log("helius " + line)
        self.set_stage(mode, "stopped", line)
        return True

    def judge(self, mode):
        ok, line = gate(mode, pilot(self.con, mode))
        self.log("helius " + line)
        self.set_stage(mode, "run" if ok else "stopped", None if ok else line)
        return ok

    def _probe(self, mode, due):
        """PROBE_CALLS single-page reads (firstbuyers: the oldest, the middle and the newest pool due; window30: the
        first in its order). A conclusive one (firstbuyers: 10 buyers or the window's end; window30: the window's
        end) is stored as a normal read; the credits of the others are booked. Passes (stage pilot) when the calls
        answered, their transactions lay inside the asked window and at least one found a buyer. A transport failure
        leaves the stage as it is (tried again at the next run). 10.12. (review): one transient error answer is
        replaced by the next pool in the list; the probe stops the mode on a definitive error answer or on two error
        answers. Returns why the mode stops now, or None."""
        cands = spread_first(due, PROBE_CALLS) if mode == "firstbuyers" else due
        answered = found = bad = 0
        errors = []
        for pool, mint, created in cands:
            if answered >= PROBE_CALLS or answered + len(errors) >= PROBE_CALLS + 1:
                break
            why = self.why_not(mode, 10)
            if why:
                return why
            r, err = self.read(mode, pool, mint, created, 1)
            if err and err[0] == "transport":
                self.log(f"helius {mode}: probe: {type(err[1]).__name__}: {str(err[1])[:160]}; tried again later")
                return "probe could not reach Helius"
            if err:
                errors.append(err[0])
                self.log(f"helius {mode}: probe {pool[:8]}: {err[0]}: {str(err[1])[:200]}")
                if err[0] == "answer" or len(errors) >= 2:
                    break
                continue
            answered += 1
            found += int(r["found"])
            bad += int(r["out_window"] > 0)
            if r["status"] != "partial":
                self.store(mode, r)
            else:
                self.w.put(lambda con, n=self.night, c=r["credits"]: _book(con, n, mode, c, 1, 0))
                self._paid(mode, r["credits"])
        if "answer" not in errors and len(errors) < 2 and not answered:
            return "probe: Helius answered with a transient error only; tried again at the next run"
        if "answer" in errors or len(errors) >= 2 or bad or not found:
            line = (f"{mode}: probe STOPPED: {answered + len(errors)} single-page reads, {found} found a buyer, "
                    f"{len(errors)} answered with an error ({'definitive' if 'answer' in errors else 'transient'}), "
                    f"{bad} with transactions outside the asked window")
            self.log("helius " + line)
            self.set_stage(mode, "stopped", line)
            return "stopped by its probe"
        self.log(f"helius {mode}: probe passed ({found} of {answered} found a buyer); pilot of {PILOT_N} "
                 "graduations next")
        self.set_stage(mode, "pilot")
        return None

    def go(self, modes=MODES):
        """Each mode that is switched on, in order; a stop that holds for every mode (the night, tonight's cap, the
        brake) ends the run. Returns {mode: why it stopped}."""
        out = {}
        for m in modes:
            if not self.cfg[m]:
                out[m] = "switched off in longtail/config.json"
                continue
            out[m] = self.mode(m)
            if _global_stop(out[m]):
                break
        self.w.close()
        return out


def _global_stop(why):
    return any(k in why for k in ("night window", "tonight's cap", "brake"))


def spread_first(due, k):
    """`due` with k pools spread evenly over it first (the oldest, ..., the newest), then the rest in its order: a
    pilot that sees every age, not only the oldest graduations."""
    k = min(max(0, int(k)), len(due))
    if k <= 0:
        return list(due)
    idx = {0} if k == 1 else {round(i * (len(due) - 1) / (k - 1)) for i in range(k)}
    return [due[i] for i in sorted(idx)] + [d for i, d in enumerate(due) if i not in idx]


def summary(con, now=None, cfg=None):
    """{mode: {on, stage, pilot, stop_reason, night, total, total_cap, failing, reread_before, read}, night_cap, since}
    for the status command and the morning line (no Helius call, no scan)."""
    now = now if now is not None else time.time()
    c = conf(cfg)
    night = night_key(now)
    out = {}
    for m in MODES:
        out[m] = {"on": c[m], "stage": stage(con, m), "pilot": pilot(con, m),
                  "stop_reason": store.kv_get(con, f"{m}:stop_reason"),
                  "night": spent(con, night=night, job=m), "total": spent(con, job=m, since=SINCE),
                  "total_cap": c["total_credits"][m], "failing": len(_fails(con, m)),
                  "reread_before": reread_before(con, m)}
    out["firstbuyers"]["done"] = store.kv_get(con, "firstbuyers:done") == "1"
    out["firstbuyers"]["read"] = dict(con.execute("SELECT status, COUNT(*) FROM fb_read WHERE src = 'helius' "
                                                  "GROUP BY status").fetchall())
    out["window30"]["read"] = dict(con.execute("SELECT status, COUNT(*) FROM early30 GROUP BY status").fetchall())
    out["window30"]["sample"] = con.execute("SELECT COUNT(*) FROM early30_sample").fetchone()[0]
    out["night_cap"] = c["night_credits"]
    out["since"] = SINCE
    return out


def lock_path():
    return os.path.join(os.path.dirname(store.path()), "helius.lock")


def _kv_try(con, key, value, log):
    try:
        store.kv_set(con, key, value)
    except sqlite3.OperationalError as e:
        con.rollback()
        log(f"helius: kv {key} not written ({e})")


QUIET = ("nothing due", "switched off in longtail/config.json")


def main(what=None, limit=None, log=print, fetch=None, con=None, night_fn=None, cfg=None,
         brake_fn=None, sleep=time.sleep, now_fn=time.time):
    """run_longtail.py helius [firstbuyers | window30 | status | reset:<mode>] [--limit N]. Without a step: both modes,
    in order, as the scheduler runs it (run_sched.py, every 20 minutes inside 01-06 Zagreb). Returns an exit code.
    The keyword arguments after con are for the tests (a fake Helius, the night, the config, the brake)."""
    con = con or store.connect()
    night_fn = night_fn or _night_now
    if what == "status":
        print(json.dumps(summary(con, cfg=cfg), indent=1, default=str))
        return 0
    if what and what.startswith("reset"):
        mode = what.split(":", 1)[1] if ":" in what else None
        if mode not in MODES:
            log("helius reset: say which mode (reset:firstbuyers or reset:window30)")
            return 2
        store.kv_set(con, f"{mode}:stage", "run")
        store.kv_set(con, f"{mode}:stop_reason", "")
        store.kv_set(con, f"{mode}:reread_before", str(int(time.time())))
        log(f"helius {mode}: stage set to run by hand (its pilot gate is not asked again; the gate of the last reads "
            "is); its 'empty' and 'error' reads before now are read once more")
        return 0
    if what and what not in MODES:
        log(f"helius: unknown step {what!r} (firstbuyers, window30, status, reset:<mode>)")
        return 2
    modes = (what,) if what else MODES
    if not night_fn():
        log("helius: Helius reads run only inside the night window (01-06 Zagreb); nothing done")
        return 0
    c = conf(cfg)
    if not any(c[m] for m in modes):
        return 0
    night = night_key(now_fn())
    if what is None and store.kv_get(con, "helius:idle") == night:
        return 0      # an earlier run tonight found nothing to do
    if fetch is None:
        if not Helius.has_key():
            if store.kv_get(con, "helius:nokey") != night:
                _kv_try(con, "helius:nokey", night, log)
                log("helius: no HELIUS_API_KEY in this process; nothing read")
            return 0
        fetch = Helius(c["rps"])
    os.makedirs(os.path.dirname(lock_path()), exist_ok=True)
    with open(lock_path(), "a+") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("helius: another run holds the lock; this one ends")
            return 0
        try:
            from usage import meter
        except Exception:  # noqa: BLE001
            meter = None
        t0 = time.time()
        r = Run(con, fetch, cfg=cfg, log=log, now_fn=now_fn, night_fn=night_fn, brake_fn=brake_fn,
                sleep=sleep, limit=limit)
        out = {}
        for m in modes:
            ctx = meter.as_script(m) if meter else None   # the daily cost line shows each job under its own name
            if ctx:
                ctx.__enter__()
            try:
                out.update(r.go((m,)))
            finally:
                if ctx:
                    ctx.__exit__(None, None, None)
            if _global_stop(out[m]):
                break
        if what is None and all(v in QUIET or v.startswith(("waits", "stopped")) for v in out.values()):
            _kv_try(con, "helius:idle", night, log)
        for m, why in out.items():
            s = r.stats[m]
            if s["pools"] or s["credits"] or why not in QUIET:
                cpg = s["credits"] / s["pools"] if s["pools"] else 0
                log(f"helius {m}: {s['pools']} graduations read, {s['credits']:,} credits ({cpg:.1f} a graduation), "
                    f"{s['found']} with a buyer; tonight {r.used_night:,}/{r.night_cap:,}, since "
                    f"{SINCE} {r.used_total[m]:,}/{r.cfg['total_credits'][m]:,}; stage {r.stage(m)}; ended: {why} "
                    f"({time.time() - t0:.0f} s)")
        if meter:
            meter.flush()
    return 0
