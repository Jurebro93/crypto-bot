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
    show a buyer. A stopped mode is started again only by hand (kv <mode>:stage = run, or run_longtail.py helius
    reset <mode>).
  * credits: at most NIGHT_CREDITS a night for both modes together and CYCLE_CREDITS[mode] in the Helius billing cycle
    (usage/account reading, else counted from CYCLE_FROM); longtail/config.json "helius" may lower them, never raise
    them. The monthly brake (usage/heliuskocnica: slow = half, stop = nothing) scales the night cap. A pool is
    started only when its worst case (its page cap) still fits.
  * only inside the night window (ops/heavy.night_now, 01-06 Zagreb), RPS requests a second, one process at a time
    (a lock file next to survival.db). Every call is metered under the job's name (usage/meter.as_script), so the
    daily cost line shows "firstbuyers" and "window30" on their own; nothing goes through the RPC disk cache
    (wallets/rpc._rpc writes every answer to disk).
  * every pool is one short write transaction (its rows, its fb_read / early30 row, the night's ledger
    helius_spend, the pilot counters); a write that finds the file locked is kept and written later, so a paid read
    is not lost; a restart goes on where it stopped (a pool with its row is never read again).
"""
import fcntl
import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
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
W30_MAX_PAGES = 30        # pilot gate: window30 pages a graduation
MIN_FOUND = 0.5           # pilot gate: share of graduations with at least one buyer found
ERR_RUN = 3               # answers with an error in a row: the run stops, and the mode too when no pool answered
NIGHT_CREDITS = 250_000   # the owner's caps (10.12.): a night, both modes together ...
CYCLE_CREDITS = {"firstbuyers": 260_000, "window30": 600_000}   # ... and per mode in the billing cycle
CYCLE_FROM = "2026-12-10"  # without an account reading the cycle is counted from the day the owner approved it
DEFAULT = {"firstbuyers": False, "window30": False, "night_credits": NIGHT_CREDITS, "cycle_credits": CYCLE_CREDITS,
           "rps": 3.0, "fb_pages": 2, "w30_pages": 50, "sample": 3000, "calib": 100}
LOCK_TRIES, LOCK_WAIT_S = 10, 30   # a write that found the file locked: tried again this often at the end
BRAKE_EVERY_S = 600       # the monthly brake is asked again this often during a run (the account is read every 15 min)


# ---------- settings -------------------------------------------------------------------------------------------------

def settings(cfg=None):
    """DEFAULT with longtail/config.json "helius" on top. Only a JSON true turns a mode on; a number can lower a cap
    or a page count, never raise one above the owner's caps."""
    raw = (paused._load() if cfg is None else cfg).get("helius")
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT, cycle_credits=dict(CYCLE_CREDITS))
    for m in MODES:
        out[m] = raw.get(m) is True

    def num(key, hi, lo=0):
        v = raw.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v:
            return min(v, hi)
        return DEFAULT[key]
    out["night_credits"] = int(num("night_credits", NIGHT_CREDITS))
    cyc = raw.get("cycle_credits") if isinstance(raw.get("cycle_credits"), dict) else {}
    for m in MODES:
        v = cyc.get(m)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
            out["cycle_credits"][m] = int(min(v, CYCLE_CREDITS[m]))
    out["rps"] = float(num("rps", 3.0, 0.1))
    out["fb_pages"] = int(num("fb_pages", 2, 1))
    out["w30_pages"] = int(num("w30_pages", 60, 1))
    out["sample"] = int(num("sample", 3000, 0))
    out["calib"] = int(num("calib", 300, 0))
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


def cycle_from(now=None, reading=None):
    """The night key from which the billing cycle's credits are counted: the account reading's cycle start
    (usage/heliuskocnica), else CYCLE_FROM."""
    try:
        if reading is None:
            from usage import heliuskocnica
            reading = heliuskocnica._reading()
        if reading and reading[3]:
            return night_key(int(reading[3]))
    except Exception:  # noqa: BLE001
        pass
    return CYCLE_FROM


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
    """getTransactionsForAddress pages of one pool, oldest first, inside a blockTime window. Through wallets/rpc._send
    (the process limiter, 429 / 5xx back-off, the usage meter of event_calendar/http) but never rpc._rpc, which
    writes every answer to disk; at most `rps` requests a second of its own."""

    def __init__(self, rps=3.0):
        from wallets import rpc
        self.rpc = rpc
        self.limit = rpc.Limiter(rps)
        self.calls = 0

    @staticmethod
    def key():
        return os.environ.get("HELIUS_API_KEY") or ""

    def __call__(self, pool, since_ts, until_ts, token=None):
        """One page -> (transactions, next pagination token or None)."""
        from event_calendar import http
        flt = {"status": "succeeded", "tokenAccounts": "balanceChanged",
               "blockTime": {"gt": int(since_ts), "lte": int(until_ts)}}
        opts = {"transactionDetails": "full", "encoding": "jsonParsed", "maxSupportedTransactionVersion": 1,
                "limit": PAGE, "sortOrder": "asc", "filters": flt}
        if token:
            opts["paginationToken"] = token
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getTransactionsForAddress",
                           "params": [pool, opts]}).encode()
        req = urllib.request.Request(f"{self.rpc.URL}?api-key={self.key()}", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": http.USER_AGENT})
        self.limit.wait()
        self.calls += 1
        data = self.rpc._send(req)
        if "error" in data:
            raise AnswerError(f"Helius getTransactionsForAddress: {data['error']}"[:300])
        res = data.get("result") or {}
        return res.get("data") or [], res.get("paginationToken")


class AnswerError(RuntimeError):
    """Helius answered, with an error for this request (not a transport failure)."""


def credits_for(n_tx):
    return max(10, -(-int(n_tx) // PAGE) * 10)


def read_pool(fetch, mode, pool, mint, created, max_pages):
    """Read one pool -> {pool, status, pages, credits, ...}. firstbuyers stops at FIRST_N buyers; window30 reads to the
    window's end. status: ok (done: 10 buyers or the window's end; window30: the window's end), empty (the window ended
    without a buyer), partial (the page cap came first). Raises what fetch raises (nothing is stored then)."""
    pages = credits = 0
    token, txs, trades, out_window, ended = None, [], [], 0, False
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
    r = {"pool": pool, "pages": pages, "credits": credits, "out_window": out_window}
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


def fb_due(con, now, limit=None):
    """[(pool, mint, created)] of graduations without first buyers (no fb_read row), oldest first."""
    sql = _universe_sql("AND NOT EXISTS (SELECT 1 FROM fb_read f WHERE f.pool = p.pool) ORDER BY p.created_ts ASC")
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    return [tuple(r) for r in con.execute(sql, {"young": int(now - MIN_AGE_S)}).fetchall()]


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
                       "WHERE NOT EXISTS (SELECT 1 FROM early30 e WHERE e.pool = s.pool)").fetchall()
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


def gate(mode, p):
    """(passed, one line) for the pilot counters p = {n, credits, pages, found}."""
    n = p.get("n", 0) or 0
    if not n:
        return False, f"{mode}: pilot without a graduation read"
    cpg, ppg, share = p.get("credits", 0) / n, p.get("pages", 0) / n, p.get("found", 0) / n
    if mode == "firstbuyers":
        ok = cpg <= FB_MAX_CREDITS and share >= MIN_FOUND
        what = f"{cpg:.1f} credits a graduation (limit {FB_MAX_CREDITS})"
    else:
        ok = ppg <= W30_MAX_PAGES and share >= MIN_FOUND
        what = f"{ppg:.1f} pages a graduation (limit {W30_MAX_PAGES})"
    return ok, (f"{mode}: pilot {'passed' if ok else 'STOPPED'}: {what}, {share:.0%} of the graduations with a buyer "
                f"(limit {MIN_FOUND:.0%}), n={n}")


# ---------- the run --------------------------------------------------------------------------------------------------

class Run:
    """One night run (firstbuyers first, then window30). fetch(pool, since, until, token) -> (txs, next token) is the
    Helius page reader (Helius() in production, a fake in the tests). reading: the Helius account reading for the
    cycle start (None: usage/heliuskocnica; False: CYCLE_FROM)."""

    def __init__(self, con, fetch, cfg=None, log=print, now_fn=time.time, night_fn=None, brake_fn=None,
                 reading=None, sleep=time.sleep, limit=None):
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
        self.since = CYCLE_FROM if reading is False else cycle_from(now, reading)
        self.night_cap = int(self.cfg["night_credits"] * self.brake_fn(now))
        self.brake_t = now
        self.used_night = spent(con, night=self.night)
        self.used_cycle = {m: spent(con, job=m, since=self.since) for m in MODES}
        self.stats = {m: {"pools": 0, "credits": 0, "found": 0} for m in MODES}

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
        self.used_cycle[mode] += credits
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
        if self.cfg["cycle_credits"][mode] - self.used_cycle[mode] < worst:
            return f"the cycle cap of {mode} reached ({self.used_cycle[mode]:,}/{self.cfg['cycle_credits'][mode]:,})"
        if self.limit is not None and self.stats[mode]["pools"] >= self.limit:
            return f"--limit {self.limit} reached"
        return None

    # -- one pool ---------------------------------------------------------------------------------------------------
    def read(self, mode, pool, mint, created, pages):
        """(result, None) or (None, (kind, error)); kind 'answer' = Helius answered with an error for this request,
        'transport' = no usable answer (network, HTTP status, a body that is not JSON)."""
        got = []

        def fetch(*a):
            data, token = self.fetch(*a)
            got.append(credits_for(len(data or [])))
            return data, token
        try:
            return read_pool(fetch, mode, pool, mint, created, pages), None
        except Exception as e:  # noqa: BLE001
            if got:    # pages answered before the failure were paid: they count against the caps
                night, credits = self.night, sum(got)
                self.w.put(lambda con: _book(con, night, mode, credits, len(got), 0))
                self._paid(mode, credits)
            if isinstance(e, AnswerError):
                return None, ("answer", e)
            if isinstance(e, (urllib.error.URLError, OSError, ValueError, RuntimeError)):
                return None, ("transport", e)
            raise

    def store(self, mode, r, pilot_add=None):
        self.done.add((mode, r["pool"]))
        self.w.put(_store_fn(mode, r, self.night, self.now_fn(), None, pilot_add))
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
            return "stopped by its pilot (" + (store.kv_get(self.con, f"{mode}:stop_reason") or "?") + ")"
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
        if st == "probe":
            why = self._probe(mode, due)
            if why:
                return why
            due = self.due(mode)
            st = self.stage(mode)
        if st == "pilot" and mode == "firstbuyers":
            due = spread_first(due, PILOT_N - (pilot(self.con, mode).get("n") or 0))
        errs, held = 0, []
        for pool, mint, created in due:
            why = self.why_not(mode, pages * 10)
            if why:
                return why
            r, err = self.read(mode, pool, mint, created, pages)
            if err:
                errs += 1
                if err[0] == "answer":
                    held.append(pool)
                self.log(f"helius {mode}: {pool[:8]}: {type(err[1]).__name__}: {str(err[1])[:160]}")
                if errs >= ERR_RUN:
                    if err[0] == "answer" and not self.stats[mode]["pools"]:
                        self.set_stage(mode, "stopped", f"{ERR_RUN} error answers in a row before any read")
                        return f"stopped: {ERR_RUN} error answers in a row before any read"
                    return f"{ERR_RUN} errors in a row ({err[0]}); tried again at the next run"
                continue
            for p in held:    # an error answer, then a good one: that pool's own request was the problem
                self.done.add((mode, p))
                self.w.put(_store_fn(mode, {"pool": p, "status": "error", "rows": [], "n": 0, "pages": 0,
                                            "credits": 0}, self.night, self.now_fn(), None))
            errs, held = 0, []
            st = self.stage(mode)
            add = {"n": 1, "credits": r["credits"], "pages": r["pages"], "found": int(r["found"])} \
                if st == "pilot" else None
            self.store(mode, r, add)
            if st == "pilot" and not self.w.pending and (pilot(self.con, mode).get("n") or 0) >= PILOT_N:
                if not self.judge(mode):
                    return "stopped by its pilot"
        return self._empty(mode, self.stage(mode), checked=False)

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

    def judge(self, mode):
        ok, line = gate(mode, pilot(self.con, mode))
        self.log("helius " + line)
        self.set_stage(mode, "run" if ok else "stopped", None if ok else line)
        return ok

    def _probe(self, mode, due):
        """PROBE_CALLS single-page reads (firstbuyers: the oldest, the middle and the newest pool due; window30: the
        first in its order). A conclusive one (firstbuyers: 10 buyers or the window's end; window30: the window's
        end) is stored as a normal read; the credits of the others are booked. Passes (stage pilot) when every call
        answered, its transactions lay inside the asked window and at least one found a buyer. A transport failure
        leaves the stage as it is (tried again at the next run). Returns why the mode stops now, or None."""
        picks = spread_first(due, PROBE_CALLS)[:PROBE_CALLS] if mode == "firstbuyers" else due[:PROBE_CALLS]
        found = bad = 0
        for pool, mint, created in picks:
            why = self.why_not(mode, 10)
            if why:
                return why
            r, err = self.read(mode, pool, mint, created, 1)
            if err and err[0] == "transport":
                self.log(f"helius {mode}: probe: {type(err[1]).__name__}: {str(err[1])[:160]}; tried again later")
                return "probe could not reach Helius"
            if err:
                bad += 1
                self.log(f"helius {mode}: probe {pool[:8]}: {str(err[1])[:200]}")
                continue
            found += int(r["found"])
            bad += int(r["out_window"] > 0)
            if r["status"] != "partial":
                self.store(mode, r)
            else:
                self.w.put(lambda con, n=self.night, c=r["credits"]: _book(con, n, mode, c, 1, 0))
                self._paid(mode, r["credits"])
        if bad or not found:
            line = (f"{mode}: probe STOPPED: {len(picks)} single-page reads, {found} found a buyer, {bad} answered "
                    "with an error or with transactions outside the asked window")
            self.log("helius " + line)
            self.set_stage(mode, "stopped", line)
            return "stopped by its probe"
        self.log(f"helius {mode}: probe passed ({found} of {len(picks)} found a buyer); pilot of {PILOT_N} "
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


def summary(con, now=None, cfg=None, reading=None):
    """{mode: {on, stage, pilot, stop_reason, night, cycle, cycle_cap, read}, night_cap, cycle_from} for the status
    command and the morning line (no Helius call, no scan)."""
    now = now if now is not None else time.time()
    c = conf(cfg)
    since = CYCLE_FROM if reading is False else cycle_from(now, reading)
    night = night_key(now)
    out = {}
    for m in MODES:
        out[m] = {"on": c[m], "stage": stage(con, m), "pilot": pilot(con, m),
                  "stop_reason": store.kv_get(con, f"{m}:stop_reason"),
                  "night": spent(con, night=night, job=m), "cycle": spent(con, job=m, since=since),
                  "cycle_cap": c["cycle_credits"][m]}
    out["firstbuyers"]["done"] = store.kv_get(con, "firstbuyers:done") == "1"
    out["firstbuyers"]["read"] = dict(con.execute("SELECT status, COUNT(*) FROM fb_read WHERE src = 'helius' "
                                                  "GROUP BY status").fetchall())
    out["window30"]["read"] = dict(con.execute("SELECT status, COUNT(*) FROM early30 GROUP BY status").fetchall())
    out["window30"]["sample"] = con.execute("SELECT COUNT(*) FROM early30_sample").fetchone()[0]
    out["night_cap"] = c["night_credits"]
    out["cycle_from"] = since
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


def main(what=None, limit=None, log=print, fetch=None, con=None, night_fn=None, cfg=None, reading=None,
         brake_fn=None, sleep=time.sleep, now_fn=time.time):
    """run_longtail.py helius [firstbuyers | window30 | status | reset:<mode>] [--limit N]. Without a step: both modes,
    in order, as the scheduler runs it (run_sched.py, every 20 minutes inside 01-06 Zagreb). Returns an exit code.
    The keyword arguments after con are for the tests (a fake Helius, the night, the config, the account reading)."""
    con = con or store.connect()
    night_fn = night_fn or _night_now
    if what == "status":
        print(json.dumps(summary(con, cfg=cfg, reading=reading), indent=1, default=str))
        return 0
    if what and what.startswith("reset"):
        mode = what.split(":", 1)[1] if ":" in what else None
        if mode not in MODES:
            log("helius reset: say which mode (reset:firstbuyers or reset:window30)")
            return 2
        store.kv_set(con, f"{mode}:stage", "run")
        store.kv_set(con, f"{mode}:stop_reason", "")
        log(f"helius {mode}: stage set to run by hand (its pilot gate is not asked again)")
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
        if not Helius.key():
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
        r = Run(con, fetch, cfg=cfg, log=log, now_fn=now_fn, night_fn=night_fn, brake_fn=brake_fn, reading=reading,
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
                    f"{s['found']} with a buyer; tonight {r.used_night:,}/{r.night_cap:,}, cycle "
                    f"{r.used_cycle[m]:,}/{r.cfg['cycle_credits'][m]:,}; stage {r.stage(m)}; ended: {why} "
                    f"({time.time() - t0:.0f} s)")
        if meter:
            meter.flush()
    return 0
