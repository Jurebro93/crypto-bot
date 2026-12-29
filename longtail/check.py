"""Check one token by its address: is it a launchpad graduation, is it still alive by the tracker's own rule, how did
graduations that were still alive at the same age fare, and what Solana says right now.

  python3 -m longtail.check <mint> [--lang en|hr] [--json]

Order of work, the cheap step first:
  a. the input must be base58 that decodes to 32 bytes, else "invalid" and no call of any kind;
  b. the tracker's database (read only): the token's graduation pool and its fate with the tracker's rule (0 calls);
  c. not in the database: one CoinGecko call for the token's pools and one for the graduation pool's hourly candles;
  d. Solana: one getMultipleAccounts (mint, pool, pump.fun bonding-curve account) on the public RPC, sent once more
     when the node does not answer in time;
  e. the cohort numbers from ui.longtailpub.summary() (no second pass over the database).

Budget (module state, in memory only): one try per CoinGecko request; the Solana read is one read, sent once more
inside the same 4 s when the node does not answer in time; no sleep, 6 s CoinGecko / 4 s RPC timeout, 8 s per check;
cache per confirmed mint 5 min (Solana part 60 s); 400 uncached checks per UTC day; 2 live checks at a time; 30 live
checks per visitor per hour (a salted hash of the visitor, never stored or logged); breakers after 2 CoinGecko / 3 RPC
failures in a row pause that source for 10 min; a bot never triggers a live call.
A Solana read that was answered is kept per confirmed token for 10 min (at most 300 tokens, in memory): when a later
check of the same token has no read of its own (the node did not answer, or no read was sent), that earlier read is
shown with the time it was made, never as "now", and it decides nothing about the token's state. In the result:
solana.read_ts (when it was read) and solana.reused = "recent" (the 60 s cache), "earlier" (kept read, no request
sent now) or "no_answer" (kept read, the request sent now was not answered); neither key on a read made now.

Never: SOLANA_RPC_URL (the real-money RPC), a signature, a trade, a wallet address in the result (the input when it is
not a mint, authorities, holders), the API key in any output, a weight or formula in the text.
10.12. (Helius plan; owner 9.12.2026, Hackathon klaster: addresses public on the token check as facts with an explorer
link, thresholds as past measurements with n): the first buyers after graduation and each one's earlier record, from
the database and the analysis' first-buyer file (_first10), never a call.
One exception (owner, 8.12.2026, "Prikaži sve javno"; Graduation Survival 2): the wallet that launched the token, with
its earlier graduations the tracker followed, as counts and dates next to the rate of all graduations of the same
months. Never a label on the wallet, never a link to a person; a program-derived address, a wallet the tracker's
wallet check does not pass and the owner's "not shown" list are never shown, and one switch hides every address.

Counted (8.12., HK-PLUS-ULAZI): every CoinGecko request the check sends goes into the tracker's own call counter (table
`calls` of the tracker's database, job "check"), the counter the judges' card, the /hackathon table and the jobs'
pacing read (same key). Only into a database that already exists, never created here; a locked database keeps the
count in memory and it is written a little later (no new storage).
"""
import base64
import collections
import hashlib
import importlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from longtail import pumpcurve as PC

RPC_DEFAULT = "https://api.mainnet-beta.solana.com"
RPC_ENV = "LONGTAIL_CHECK_RPC_URL"   # never SOLANA_RPC_URL: that one is the real-money RPC (trade/wallet.py)
PUMPSWAP_PROGRAM = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
TOKEN_PROGRAMS = {"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA": "token",
                  "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb": "token-2022"}
RISKY_EXT = ("permanentDelegate", "transferFeeConfig", "transferHook", "defaultAccountState", "nonTransferable",
             "pausableConfig")
CG_TIMEOUT_S = 6.0
RPC_TIMEOUT_S = 4.0
# 14.12. (judge check): the public node now and then does not answer in time (8 of 32 page loads, each lost after
# the whole RPC_TIMEOUT_S). The first try gets RPC_TRY_S; when it times out, the same read is sent once more with
# what is left of RPC_TIMEOUT_S, so the answer never takes longer than before.
RPC_TRY_S = 2.5
RPC_RETRY_MIN_S = 0.5   # no second try with less time than this left
TOTAL_S = 8.0
CACHE_S = 300
RPC_CACHE_S = 60
# 14.12. (judge check, second round): two tries still leave loads without an answer from the node. The Solana part of
# the last answered read of a token is kept this long and shown, with its own time, when a later check has none.
LAST_READ_S = 600
LAST_READ_N = 300   # tokens whose last read is kept; the oldest read leaves first
DAY_CAP = 400
CONCURRENT = 2
VISITOR_HOUR = 30
CG_BREAK_N, RPC_BREAK_N, BREAK_S = 2, 3, 600
WINDOW_H = 168
PEAK_ODD_X = 1000   # 9.12.: a peak above this multiple of the graduation price is called unusually high, not shown
HORIZON_CANDLES = 170   # collect.finalize stores HORIZON_H + 2 hourly candles from the pool's creation
PATH_MAX = 200
BOT_RE = re.compile(r"bot|crawl|spider|preview|fetch|facebookexternalhit|whatsapp", re.I)   # 8.12.: link previews of a
# shared ?token= check link (Facebook, Instagram, WhatsApp) carry none of the five words
ADDR_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
CREDIT = "Data by CoinGecko API (https://www.coingecko.com/en/api/) · onchain reads: Solana mainnet public RPC"
STATES = ("graduated", "on_curve", "not_launchpad", "not_token", "invalid", "not_indexed", "unavailable", "busy")

_lock = threading.Lock()
_sem = threading.BoundedSemaphore(CONCURRENT)
_SALT = os.urandom(16)
_st = {}


def _fresh_state():
    return {"day": None, "n": {"checks": 0, "cg": 0, "rpc": 0, "cached": 0, "refused": 0}, "uncached": 0,
            "cache": {}, "visitors": {}, "last": collections.OrderedDict(),
            "brk": {"cg": {"fails": 0, "until": 0.0}, "rpc": {"fails": 0, "until": 0.0}}}


def reset():
    """Forget the counters, the cache, the visitors and the breakers (tests; a restart does the same)."""
    with _lock:
        _st.clear()
        _st.update(_fresh_state())
    with _cnt_lock:
        t = _cnt.get("timer")
        if t is not None:
            t.cancel()
        _cnt.update(pend={}, timer=None, tries=0)


# ---------- the tracker's call counter (8.12., HK-PLUS-ULAZI item 4) ----------------------------------------------------
# The check's CoinGecko requests are counted where the tracker's jobs count theirs: INSERT into `calls` (day, job, n)
# of the tracker's database, job "check". The write never holds up a check for long: one short try after the check,
# then a few background retries; until written, the counts wait in memory (pend), at most PEND_DAYS days of them.

JOB = "check"
COUNT_WAIT_S = 0.5          # the try right after a check that sent requests (the collector holds its write lock
                            # through a whole step, so this try often fails and the background retry writes)
COUNT_RETRY_S = 20.0        # a locked database: try again this much later, in a background timer
COUNT_RETRY_WAIT_S = 5.0
COUNT_TRIES = 30
PEND_DAYS = 3

_cnt_lock = threading.Lock()     # guards _cnt
_flush_lock = threading.Lock()   # one write at a time, so a count is never written twice
_cnt = {"pend": {}, "timer": None, "tries": 0}


def _db_file():
    from ui import longtailpub as LT
    path = LT.db_path()
    try:
        return path if path and os.path.isfile(path) and os.path.getsize(path) > 0 else None
    except OSError:
        return None


def _pend_add(now, n):
    if not n:
        return
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    with _cnt_lock:
        p = _cnt["pend"]
        p[day] = p.get(day, 0) + int(n)
        for old in sorted(p)[:-PEND_DAYS]:
            p.pop(old, None)


def pending_calls():
    """{UTC day: CoinGecko calls of the check not yet written into the tracker's counter} (tests, diagnostics)."""
    with _cnt_lock:
        return dict(_cnt["pend"])


def flush_calls(wait=COUNT_WAIT_S, block=True):
    """Write the pending counts into the tracker's counter. True when nothing is left pending. Without the tracker's
    database there is no counter to write into: the counts are dropped (a judge's copy without a store).
    block=False (a visitor's request): when another write is under way (the background retry can wait up to
    COUNT_RETRY_WAIT_S for the collector's lock) return False at once instead of waiting for it."""
    if not _flush_lock.acquire(blocking=block):
        return False
    try:
        with _cnt_lock:
            todo = dict(_cnt["pend"])
        if not todo:
            return True
        path = _db_file()
        if path is None:
            with _cnt_lock:
                _cnt["pend"].clear()
            return True
        try:
            con = sqlite3.connect(path, timeout=wait)
            try:
                con.executemany("INSERT INTO calls (day, job, n) VALUES (?,?,?) "
                                "ON CONFLICT(day, job) DO UPDATE SET n = n + excluded.n",
                                [(day, JOB, n) for day, n in sorted(todo.items())])
                con.commit()
            finally:
                con.close()
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                return False   # locked or busy: kept for the next try
            with _cnt_lock:    # a database without the tracker's counter: nothing to count into
                _cnt["pend"].clear()
            return True
        except sqlite3.Error:
            return False
        with _cnt_lock:
            p = _cnt["pend"]
            for day, n in todo.items():
                left = p.get(day, 0) - n
                if left > 0:
                    p[day] = left
                else:
                    p.pop(day, None)
            return not p
    finally:
        _flush_lock.release()


def _retry():
    with _cnt_lock:
        _cnt["timer"] = None
    if flush_calls(COUNT_RETRY_WAIT_S):
        with _cnt_lock:
            _cnt["tries"] = 0
        return
    with _cnt_lock:
        _cnt["tries"] += 1
        again = _cnt["tries"] < COUNT_TRIES
    if again:
        _retry_later()


def _retry_later():
    with _cnt_lock:
        if _cnt["timer"] is not None:
            return
        t = threading.Timer(COUNT_RETRY_S, _retry)
        t.daemon = True
        _cnt["timer"] = t
    t.start()


def _count_calls(made=0):
    """After a check: write what is pending; on a locked database leave it to the background retry. Never waits for
    another write, and a check that sent no CoinGecko request (cache, database token) does not wait for the lock at
    all: the collector holds its write lock through a whole step, so a wait would slow a check that called nothing."""
    try:
        if not pending_calls():
            return
        ok = flush_calls(COUNT_WAIT_S if made else 0.0, block=False)
        with _cnt_lock:
            _cnt["tries"] = 0
        if not ok:
            _retry_later()
    except Exception:  # noqa: BLE001 - counting never breaks a check
        pass


reset()


def _roll(now):
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if _st["day"] != day:
        _st["day"] = day
        _st["n"] = {k: 0 for k in _st["n"]}
        _st["uncached"] = 0


def stats():
    """Today's counters: checks, cg, rpc, cached, refused (no mint, no visitor), plus the uncached count and cap."""
    with _lock:
        return {"day": _st["day"], **_st["n"], "uncached": _st["uncached"], "cap": DAY_CAP}


def _count(key, k=1):
    with _lock:
        _st["n"][key] += k


# ---------- gates -------------------------------------------------------------------------------------------------------

def _visitor(client):
    return hashlib.sha256(_SALT + str(client).encode()).hexdigest()[:20] if client else None


def _gate(client, ua, now):
    """None when a live call may go out now (and counts it), else the reason: bot, cap or visitor."""
    if ua and BOT_RE.search(ua):
        return "bot"
    vk = _visitor(client)
    with _lock:
        _roll(now)
        if _st["uncached"] >= DAY_CAP:
            return "cap"
        if vk:
            vs = _st["visitors"]
            if len(vs) > 5000:
                vs.clear()
            hits = [t for t in vs.get(vk, ()) if now - t < 3600]
            if len(hits) >= VISITOR_HOUR:
                vs[vk] = hits
                return "visitor"
            vs[vk] = hits + [now]
        _st["uncached"] += 1
    return None


def _ungate(client, now):
    vk = _visitor(client)
    with _lock:
        _st["uncached"] = max(0, _st["uncached"] - 1)
        hits = _st["visitors"].get(vk) if vk else None
        if hits and hits[-1] == now:
            hits.pop()


def _brk_open(src, now):
    with _lock:
        return _st["brk"][src]["until"] > now


def _brk_note(src, ok, now):
    with _lock:
        b = _st["brk"][src]
        if ok:
            b["fails"] = 0
            return
        b["fails"] += 1
        if b["fails"] >= (CG_BREAK_N if src == "cg" else RPC_BREAK_N):
            b["until"] = now + BREAK_S
            b["fails"] = 0


# ---------- single-shot fetches -----------------------------------------------------------------------------------------

def _urlopen(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)   # looked up at call time, so a patched urlopen applies


class _Fail(Exception):
    """A failed outside call; `brk` says whether it counts toward the breaker (429, 5xx, timeout, no network)."""

    def __init__(self, brk=True, slow=False):
        super().__init__("unavailable")
        self.brk = brk
        self.slow = slow   # 14.12.: no answer within the timeout (the one failure the Solana read tries again)


def _read(fetch, req, timeout):
    try:
        with fetch(req, timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"data": []}
        raise _Fail(e.code == 429 or e.code >= 500) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        slow = isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)
        raise _Fail(True, slow) from None
    except (ValueError, TypeError, AttributeError):
        raise _Fail(False) from None


def _cg(fetch, path, params, timeout, free=False):
    """free: never the paid key (a token outside the tracker's random sample)."""
    from longtail import gecko as G
    g = G.Gecko()   # host and header from the environment; no call is made here
    if g.own:       # 22.12.: MemeSonar's own key: only inside its shared day budget, else the public API as without a key
        from event_calendar import http as H
        if free or not H.cg_take_strict("provjera")[0]:
            H._cg_free("provjera")
            g = G.Gecko(key="", demo=False)
    url = g.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
    headers = {"accept": "application/json", "user-agent": G.UA}
    if g.header:
        headers[g.header] = g.key
    return _read(fetch, urllib.request.Request(url, headers=headers), timeout)


def rpc_url():
    return (os.environ.get(RPC_ENV) or "").strip() or RPC_DEFAULT


def _rpc(fetch, method, params, timeout):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(rpc_url(), data=body, headers={"content-type": "application/json"})
    d = _read(fetch, req, timeout)
    if not isinstance(d, dict) or d.get("error") or not isinstance(d.get("result"), dict):
        raise _Fail(True)
    return d["result"]


# ---------- the tracker's database ----------------------------------------------------------------------------------

def _lt2():
    """longtail.lt2 (LT2: the one fate rule with rugs, creators and the wallet check) when it is importable, else None:
    without it the check answers exactly as before it existed."""
    try:
        return importlib.import_module("longtail.lt2")
    except Exception:  # noqa: BLE001 - a missing or broken module means today's behaviour
        return None


def _lt2_fn(name):
    m = _lt2()
    f = getattr(m, name, None) if m is not None else None
    return f if callable(f) else None


def pool_fate(con, pool):
    """The ui.longtailpub.pool_fates row of one pool, or None (see _pool_fate_full)."""
    r = _pool_fate_full(con, pool)
    return _public_row(r) if r else None


def _pool_fate_full(con, pool, prior=True):
    """The tracker's row of one pool, or None when the tracker leaves it out. first_per_token is the caller's job
    (check() takes the earliest such pool).

    LT2 (one rule in one place): when longtail.lt2.fate_one is there, its row is the answer (the same rule as the
    tracker's pages: silent pools, day candles after 7 days, rug, creator), and the hourly path below is kept only for
    the small chart (the chart stays at 7 days). lt2 leaving the pool out leaves it out here too. Without lt2, or when
    it raises, today's rule (_pool_fate_today). prior=False: without the creator's count (lt2.fate_one)."""
    out = _pool_fate_today(con, pool)
    one = _lt2_fn("fate_one")
    if one is None:
        return out
    try:
        row = one(con, pool) if prior else one(con, pool, prior=False)
    except Exception:  # noqa: BLE001 - a failing lt2 step falls back to today's rule, the check goes on
        return out
    if not isinstance(row, dict):
        return None
    merged = dict(row)
    merged["_p0"], merged["_pts"] = (out["_p0"], out["_pts"]) if out else (None, [])
    merged["_src"] = out["_src"] if out else None
    merged["_lt2"] = True
    return merged


def _pool_fate_today(con, pool):
    """The ui.longtailpub.pool_fates row of one pool (same pts, same 24 h volume, same is_grad, same obs_price), or
    None when pool_fates would leave it out."""
    from longtail import analyze as A
    from ui import longtailpub as LT
    rows = LT._q(con, "SELECT * FROM pools WHERE pool=?", pool)
    if not rows:
        return None
    row = rows[0]
    fate = None
    c = LT._q(con, "SELECT pool, ts, o, c, v FROM candles WHERE pool=? AND ts>0 ORDER BY ts", pool)
    if c and row["created_ts"]:
        pts, win, s = [], [], 0.0
        for x in c:
            win.append((x[1], x[4] or 0))
            s += x[4] or 0
            while win and win[0][0] <= x[1] - 86400:
                s -= win.pop(0)[1]
            pts.append(((x[1] + 3600 - row["created_ts"]) / 3600, x[3], s))
        fate = (row["price0"] or c[0][2], pts, c[-1][3], c[-1][1])
    o = LT._q(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts", pool)
    last_obs = (o[-1][5], o[-1][1]) if o else (None, None)
    if fate is None:
        if not o:
            return None
        # LT2 lane D: each reading's price as pool_fates reads it (analyze.obs_price, hk/q H17): a pool whose liquidity
        # was pulled keeps a meaningless pool price while the FDV of the same reading shows the fall
        p0 = row["price0"]
        f0 = row["fdv0"] or (p0 or 0) * 1e9
        fate = (p0, [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in o if x[2] is not None], None, None)
    p0, pts, last_c, last_c_ts = fate
    fdv0 = row["fdv0"] or (p0 or 0) * 1e9
    if not (p0 and pts and A.is_grad(fdv0)):
        return None
    ev, last, peak = A.fate(p0, pts)
    fnow, fts = last_obs
    if last_c_ts and (not fts or last_c_ts + 3600 > fts):
        fnow, fts = (last_c or 0) * 1e9, last_c_ts + 3600
    out = {"pool": pool, "launchpad": LT._launchpad(row), "name": row["name"], "token": row["token"],
           "created_ts": row["created_ts"], "event": ev, "last": last, "peak_x": round(peak, 2),
           "fdv0": row["fdv0"], "fdv_now": fnow, "last_ts": fts}
    out["_p0"], out["_pts"] = p0, pts
    # 8.12. (HK-PLUS-GRAF): the chart's caption names its source; a pool younger than the window has only the live
    # re-reads (obs), the hourly candles are stored once it is a week old (collect.finalize)
    out["_src"] = "candles" if last_c_ts else "reads"
    return out


def _public_row(r):
    return {k: v for k, v in r.items() if not k.startswith("_")}


def _db_token(con, mint, prior=True):
    """The token's graduation in the database (earliest pool that pool_fates keeps), or None."""
    from ui import longtailpub as LT
    best = None
    for r in LT._q(con, "SELECT pool FROM pools WHERE token=?", mint):
        f = _pool_fate_full(con, r[0], prior)
        if f and (best is None or (f["created_ts"] or 0) < (best["created_ts"] or 0)):
            best = f
    return best


def _db_outside(con, mint):
    """The graduation of a token outside the tracker's random sample (own_new 'izvan', longtail/vlastiti.py): what Solana
    told about it, or None. It has no price in the store."""
    from ui import longtailpub as LT
    r = LT._q(con, "SELECT pool, created_ts FROM own_new WHERE token=? AND state='izvan' ORDER BY created_ts", mint)
    return {"pool": r[0][0], "created_ts": r[0][1], "launchpad": "pump.fun"} if r else None


def _db_extra(con, pool):
    from ui import longtailpub as LT
    # 10.12. (Helius plan): the top-5 share also for an older graduation whose first 30 minutes were read from Solana
    # (early30), in the tracker's order (ui/longtailpub.first30_rows)
    top5 = LT.top5_of(con, pool)
    liq = LT._q(con, "SELECT liq FROM obs WHERE pool=? AND liq IS NOT NULL ORDER BY ts DESC LIMIT 1", pool)
    return top5, (liq[0][0] if liq else None)


# ---------- CoinGecko (live) ----------------------------------------------------------------------------------------

def _pts_from_candles(rows, created_ts):
    """((age_h, close, trailing 24 h volume) ...) exactly as ui.longtailpub.pool_fates builds them, and the first open."""
    pts, win, s = [], [], 0.0
    rows = sorted(r for r in rows if r and r[0] and r[0] > 0)
    for x in rows:
        ts, v = int(x[0]), float(x[5] or 0)
        win.append((ts, v))
        s += v
        while win and win[0][0] <= ts - 86400:
            s -= win.pop(0)[1]
        pts.append(((ts + 3600 - created_ts) / 3600, float(x[4]), s))
    return pts, (float(rows[0][1]) if rows else None)


def _live_cg(mint, fetch, deadline, now, calls, free=False):
    """{"cand": graduated|on_curve|not_indexed|not_launchpad, "snap", "created", "pts", "p0"}. Raises _Fail.
    calls["cg"] counts every request sent, also one that fails. free: see _cg."""
    from longtail import collect as C
    from longtail import gecko as G
    out = {}
    calls["cg"] += 1
    d = _cg(fetch, f"/networks/solana/tokens/{mint}/pools", {"include": "dex,base_token,quote_token"},
            max(0.5, min(CG_TIMEOUT_S, deadline - time.monotonic())), free)
    snaps = [G.snapshot(p) for p in (d.get("data") or []) if isinstance(p, dict)]
    snaps = [s for s in snaps if s["pool"] and s["token"] == mint]
    out["token_seen"] = bool(snaps)
    # A dead graduation has little liquidity left, so the pool is picked without the liquidity floor of discovery.
    grads = [s for s in snaps if C.is_graduation(s, check_liq=False) and C._ts(s["created"])]
    if not grads:
        curve = any(s["dex"] == "pump-fun" for s in snaps)
        out["cand"] = "on_curve" if curve else ("not_launchpad" if snaps else "not_indexed")
        if curve:
            out["name"] = next(s["name"] for s in snaps if s["dex"] == "pump-fun")
        return out
    snap = min(grads, key=lambda s: C._ts(s["created"]))
    created = C._ts(snap["created"])
    out.update(cand="graduated", snap=snap, created=created)
    params = {"aggregate": 1, "limit": PATH_MAX, "currency": "usd", "token": "base"}
    end = created + HORIZON_CANDLES * 3600   # the tracker's own window (collect.finalize): 7 days and 2 hours
    if now > end:   # an old pool: its first 170 hours, as the tracker stores them, still one call
        params["before_timestamp"] = int(end)
    if deadline - time.monotonic() < 0.5:
        out["candles_fail"] = False
        return out
    calls["cg"] += 1
    try:
        c = _cg(fetch, f"/networks/solana/pools/{snap['pool']}/ohlcv/hour", params,
                max(0.5, min(CG_TIMEOUT_S, deadline - time.monotonic())), free)
    except _Fail as e:   # the graduation is known; only its path is missing (no fate, not cached)
        out["candles_fail"] = e.brk
        return out
    data = c.get("data") if isinstance(c.get("data"), dict) else {}
    rows = (data.get("attributes") or {}).get("ohlcv_list") or []
    rows = [r for r in rows if r and r[0] and r[0] < end]
    out["pts"], out["p0"] = _pts_from_candles(rows, created)
    return out


# ---------- Solana (live) -------------------------------------------------------------------------------------------

def _live_rpc(mint, pool, curve, fetch, deadline, calls):
    """{"is_mint", "slot", "token_program", "mint_auth", "freeze_auth", "risky_ext", "pool_program", "curve"}."""
    keys = [mint] + [k for k in (pool, curve) if k]
    end = min(deadline, time.monotonic() + RPC_TIMEOUT_S)   # both tries end where the one read ended before
    t = min(RPC_TRY_S, end - time.monotonic())
    if t < 0.3:
        raise _Fail(False)
    params = [keys, {"encoding": "jsonParsed", "commitment": "confirmed"}]
    calls["rpc"] += 1
    try:
        r = _rpc(fetch, "getMultipleAccounts", params, t)
    except _Fail as e:
        t = end - time.monotonic()
        if not e.slow or t < RPC_RETRY_MIN_S:
            raise
        calls["rpc"] += 1   # a second request went out: counted like the first
        r = _rpc(fetch, "getMultipleAccounts", params, t)
    vals = r.get("value") or []
    if len(vals) != len(keys):
        raise _Fail(True)
    out = {"slot": (r.get("context") or {}).get("slot"), "is_mint": False, "token_program": None,
           "mint_auth": None, "freeze_auth": None, "risky_ext": [], "pool_program": None, "curve": None}
    m = vals[0]
    data = (m or {}).get("data")
    if m and isinstance(data, dict) and (data.get("parsed") or {}).get("type") == "mint" \
            and m.get("owner") in TOKEN_PROGRAMS:
        info = (data.get("parsed") or {}).get("info") or {}
        out.update(is_mint=True, token_program=TOKEN_PROGRAMS[m["owner"]],
                   mint_auth=info.get("mintAuthority") is not None,
                   freeze_auth=info.get("freezeAuthority") is not None,
                   risky_ext=sorted({e.get("extension") for e in (info.get("extensions") or [])
                                     if isinstance(e, dict) and e.get("extension") in RISKY_EXT}))
    i = 1
    if pool:
        p = vals[i]
        i += 1
        if p:
            out["pool_program"] = "pumpswap" if p.get("owner") == PUMPSWAP_PROGRAM else "other"
    if curve:
        c = vals[i]
        if c:
            raw = b""
            d = c.get("data")
            if isinstance(d, list) and d and d[-1] == "base64":
                try:
                    raw = base64.b64decode(d[0])
                except (ValueError, TypeError):
                    raw = b""
            out["curve"] = PC.parse_curve(raw) if c.get("owner") == PC.PUMP_PROGRAM else "unknown"
            if c.get("owner") == PC.PUMP_PROGRAM:
                out["creator"] = _curve_creator(raw)   # LT2: from the bytes this call already returned (no new call)
    return out


def _curve_creator(raw):
    """{"wallet", "pda"} read from a pump.fun curve account's bytes by pumpcurve.curve_creator (LT2, the collection
    lane's function), or None: that function is missing, the bytes hold no creator, or anything goes wrong."""
    fn = getattr(PC, "curve_creator", None)
    if not callable(fn):
        return None
    try:
        who, pda = fn(raw)
    except Exception:  # noqa: BLE001
        return None
    who = _valid(who)
    return {"wallet": who, "pda": bool(pda)} if who else None


# ---------- cohort ------------------------------------------------------------------------------------------------------

def _s_at(curve, x):
    s = 1.0
    for t, v in curve or ():
        if t <= x:
            s = v
        else:
            break
    return s


def _cohort(res, top5):
    """cond, similar and first_buyers from summary() (nothing when it is computing or empty). Returns the summary's
    data (or None), so what follows reads the same copy."""
    from ui import longtailpub as LT
    try:
        data, state = LT.summary()
    except Exception:  # noqa: BLE001
        data, state = None, "empty"
    if state != "ok" or not isinstance(data, dict):
        return None
    _cohort_fill(res, top5, data)
    return data


def _cohort_fill(res, top5, data):
    from ui import longtailpub as LT
    lp, age = res["launchpad"], res["age_h"]
    g = (data.get("launchpads") or {}).get(lp)
    if g:
        res["sample"] = {"launchpad": lp, "first_ts": g.get("first_ts"), "n": g.get("n")}
        uz = (data.get("lt2") or {}).get("sample")      # 28.12.: when it was a random sample (longtail/lt2.uzorak)
        if uz and lp == "pump.fun":
            res["sample"]["random"] = uz["periods"]
    if not res.get("fate"):   # outside the tracker's graduation rule: no cohort numbers for it
        return
    fate = res["fate"]
    if g and age is not None and age < WINDOW_H and not fate.get("dead"):
        s_age = _s_at(g.get("curve"), age)
        for to in (24, WINDOW_H):
            cp = (g.get("cp") or {}).get(str(to)) or {}
            if to <= age or s_age <= 0:
                continue
            if (cp.get("at_risk") or 0) >= LT.MIN_GROUP and LT._ripe(cp.get("old")):
                res["cond"].append({"to_h": to, "share": round(min(1.0, _s_at(g.get("curve"), to) / s_age), 4),
                                    "n": cp["at_risk"]})
    b = LT._bucket_fdv(res.get("_fdv0"))
    sim = (data.get("similar") or {}).get(f"{lp}|{b}") if b else None
    if sim and (sim.get("n") or 0) >= LT.MIN_GROUP:
        r24, r168 = LT._ripe(sim.get("old24")), LT._ripe(sim.get("old168"))
        if r24 or r168:
            res["similar"] = {"s24": sim.get("s24") if r24 else None, "s168": sim.get("s168") if r168 else None,
                              "n": sim["n"], "ripe24": r24, "ripe168": r168, "bucket": b}
    if top5 is not None:
        pct = LT.percentile(data.get("top5_q"), top5)
        if pct is not None:
            res["first_buyers"] = {"pct": pct, "share": round(top5, 4)}


# ---------- LT2: who launched it ----------------------------------------------------------------------------------------
# Everything here reads the tracker's database and summary(): no outside call. Without longtail/lt2.py (or when it
# fails) the result has no creator part and the page shows none, as before.

CREATOR_ROWS = 5            # earlier graduations listed under the creator
# A creator the tracker's wallet check has not read yet (no wallet_kind row) and with no earlier graduation the tracker
# followed: True shows the bare address (the pump.fun curve account names it; nothing is counted against it), False
# keeps every address back until the wallet check passed. One place to change it.
SHOW_UNREAD_FIRST = True
FATES = ("rug", "slow", "alive", "young")


def _int(x):
    try:
        return max(0, int(x))
    except (TypeError, ValueError):
        return 0


def _history(h, pool, created):
    """lt2.creator_history's dict with plain numbers, at most CREATOR_ROWS rows, never this token's own pool and never
    a graduation that came after it (lt2 already leaves both out; the rows are checked once more), or None."""
    if not isinstance(h, dict):
        return None
    items = []
    for it in h.get("items") or ():
        if not isinstance(it, dict) or it.get("pool") == pool or it.get("fate") not in FATES:
            continue
        ts = it.get("created_ts")
        if created and ts and ts >= created:
            continue
        items.append({"pool": _valid(it.get("pool")), "name": it.get("name"), "created_ts": ts, "fate": it["fate"]})
    exp = h.get("expected_died_24h")
    return {"n": _int(h.get("n")), "died_24h": _int(h.get("died_24h")), "old_24h": _int(h.get("old_24h")),
            "expected_died_24h": float(exp) if isinstance(exp, (int, float)) and not isinstance(exp, bool) else None,
            "stands_out": h.get("stands_out") is True, "rugs": _int(h.get("rugs")),
            "rugs_known": _int(h.get("rugs_known")), "alive_7d": _int(h.get("alive_7d")),
            "old_7d": _int(h.get("old_7d")), "first_ts": h.get("first_ts"), "last_ts": h.get("last_ts"),
            "items": items[:CREATOR_ROWS], **({"outside": _int(h["outside"])} if h.get("outside") else {})}


def _may_show(m, con, who, hist):
    """True when the creator's address itself may be on the page. The owner's switch is on, the address is an
    ordinary keypair address (never a program-derived one), it is not on the owner's "not shown" list, and:
      * the tracker's wallet check passes (lt2.listable), or
      * the check has no reading of this wallet yet (no wallet_kind row) and nothing but the bare address would be
        shown: the tracker followed no earlier graduation of it. Counts of deaths and rugs are put next to an address
        only after the wallet check passed; a wallet the check read as a program or service account is never shown."""
    from ui import longtailpub as LT
    try:
        if not m.show_wallets() or not PC.on_curve(PC.b58decode(who)):
            return False
        hidden = m.not_shown() if callable(getattr(m, "not_shown", None)) else ()
        if who in hidden:
            return False
    except Exception:  # noqa: BLE001 - when in doubt the address stays out
        return False
    try:
        if con is not None and m.listable(con, who):
            return True
    except Exception:  # noqa: BLE001
        pass
    if not SHOW_UNREAD_FIRST or hist is None or hist["n"]:
        return False
    try:
        # 9.12. (review F1): a wallet that launched more than one token we track is not shown before the wallet check
        # read it, even on its oldest token (service and program wallets launch many: they were shown there)
        many = con is not None and ((LT._q(con, "SELECT COUNT(DISTINCT token) FROM creators WHERE creator=?", who)
                                     or [[0]])[0][0] or 0) > 1
    except Exception:  # noqa: BLE001 - when in doubt the address stays out
        return False
    if many:
        return False
    try:
        return not (con is not None and LT._q(con, "SELECT 1 FROM wallet_kind WHERE wallet=?", who))
    except Exception:  # noqa: BLE001 - no wallet check table yet: nothing has been read about this wallet
        return True


def _creator(res, con, db, rpc_part, d_lt2):
    """res["creator"] = {"known", "src", "wallet", "hist"}: `src` "gt" (CoinGecko's token info: who launched it),
    "curve" (the creator wallet on the pump.fun curve account, which receives the creator fees) or another collection
    source; `wallet` the address only when it may be shown; `hist` the wallet's earlier graduations the tracker
    followed. From the tracker's row; for a token not in the store (or without a creator row yet), from the curve
    bytes the Solana read of this check returned. Nothing without longtail.lt2."""
    m = _lt2()
    if m is None or not callable(getattr(m, "show_wallets", None)):
        return
    who = src = None
    if isinstance(db, dict) and db.get("_lt2") and _valid(db.get("creator")):
        who, src = db["creator"], db.get("creator_src") or "curve"
    elif isinstance(rpc_part, dict) and isinstance(rpc_part.get("creator"), dict) \
            and not rpc_part["creator"].get("pda"):
        who, src = _valid(rpc_part["creator"].get("wallet")), "curve"
    out = {"known": bool(who), "src": src if who else None, "wallet": None, "hist": None}
    res["creator"] = out
    if not who:
        return
    if con is not None and callable(getattr(m, "creator_history", None)):
        try:
            rates = m.month_rates(d_lt2) if isinstance(d_lt2, dict) and callable(getattr(m, "month_rates", None)) \
                else None
        except Exception:  # noqa: BLE001 - without the months' rates the counts stand alone
            rates = None
        try:
            out["hist"] = _history(m.creator_history(con, who, before_ts=res["created_ts"], limit=CREATOR_ROWS,
                                                     exclude_pool=res["pool"], month_rates=rates),
                                   res["pool"], res["created_ts"])
        except Exception:  # noqa: BLE001
            out["hist"] = None
    out["wallet"] = who if _may_show(m, con, who, out["hist"]) else None


# ---------- 10.12. (Helius plan): the first buyers after graduation and their earlier record ----------------------------
# Owner, 9.12. (Hackathon klaster): wallet addresses are public on the token check as facts with an explorer link, never
# a label. The first FIRST_N distinct buyers in the graduation pool come from the analysis' first-buyer file
# (longtail/hkanaliza.write_fb, rewritten with the analysis every few hours; primary-key reads only). A pool read since
# then is looked up in the newest FRESH_ROWS rows of early_trades only (a bounded rowid range: the table has millions
# of rows and no index on pool), and only when its first buyers were read in full (fb_read 'ok' or a complete trades
# read). Each buyer's earlier record: graduations in the file where it was also among the first buyers and whose first
# week had ended before this token graduated (how many reached 2x, how many died in that week). 0 outside calls.
FRESH_ROWS = 50_000


def _fb_file(db=None):
    """(read-only connection, meta) of the analysis' first-buyer file, or None (missing, unreadable, other version)."""
    from longtail import hkanaliza as HK
    from ui import longtailpub as LT
    path = HK.fb_path(db or LT.db_path())
    if not os.path.isfile(path):
        return None
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error:
        return None
    try:
        meta = dict(c.execute("SELECT key, value FROM meta").fetchall())
        if meta.get("v") == str(HK.FB_V):
            return c, meta
    except sqlite3.Error:
        pass
    c.close()
    return None


def _fb_fresh(con, pool, mark, src=None):
    """The first FIRST_N distinct buyers of a pool from early_trades rows after `mark` (at most the newest
    FRESH_ROWS rows), as (wallet, first buy ts) in the analysis' order (time, then address); [] when none. src: where
    the pool's first buyers come from (only that read's rows, hkanaliza._row_kind_ok). 10.12. (review): a pool whose
    rows start right at the range's lower edge, where FRESH_ROWS (not the mark) set it, may have earlier rows below it:
    [] then (nothing shown) rather than later buyers shown as the first."""
    from longtail import hkanaliza as HK
    from ui import longtailpub as LT
    hi = (LT._q(con, "SELECT MAX(rowid) FROM early_trades") or [[0]])[0][0] or 0
    mark = int(mark or 0)
    lo = max(mark, hi - FRESH_ROWS)
    if hi <= lo:
        return []
    first, low = {}, None
    for rid, w, ts, usd in LT._q(con, "SELECT rowid, wallet, ts, usd FROM early_trades WHERE rowid > ? AND rowid <= ? "
                                      "AND pool = ? AND side = 'buy'", lo, hi, pool):
        if not HK._row_kind_ok(src, usd):
            continue
        low = rid if low is None else min(low, rid)
        if w and ts is not None and (w not in first or ts < first[w]):
            first[w] = ts
    if low is not None and low == lo + 1 and lo > mark:
        return []
    return sorted(first.items(), key=lambda x: (x[1], x[0]))[:HK.FIRST_N]


def _first10(res, con):
    """res["first10"] = {"state": "ok" | "empty" | "none", "src", "buyers": [{"wallet" (None when it may not be
    shown), "after_s", "prior": {"n", "x2", "dead"} or None}], "with_record", "good", "dead_rec", "first_n"}."""
    from longtail import hkanaliza as HK
    from longtail import lt2
    from ui import longtailpub as LT
    pool, created = res.get("pool"), res.get("created_ts")
    out = {"state": "none", "src": None, "buyers": [], "with_record": 0, "good": 0, "dead_rec": 0,
           "first_n": HK.FIRST_N, "records": False}
    res["first10"] = out
    if not pool or not created:
        return
    st = LT._q(con, "SELECT src, status FROM fb_read WHERE pool=?", pool) if con is not None else []
    full = LT._q(con, "SELECT 1 FROM snipers WHERE pool=? AND complete = 1", pool) if con is not None else []
    # 10.12. (review): as hkanaliza._fb_src, the pool's fb_read row decides when it has one ('ok' only); a complete
    # trades read counts only for a pool without one
    if st:
        read_ok = st[0][1] == "ok"
        out["src"] = (st[0][0] or "?") if read_ok else None
    else:
        read_ok = bool(full)
        out["src"] = "trades" if full else None
    f = _fb_file()
    fc, meta = f if f else (None, {})
    try:
        rows = fc.execute("SELECT wallet, ts FROM fb WHERE pool=? ORDER BY rank", (pool,)).fetchall() if fc else []
        if not rows and read_ok and con is not None:
            rows = _fb_fresh(con, pool, meta.get("mark"), out["src"])
        if not rows:
            out["state"] = "empty" if st and st[0][1] == "empty" else "none"
            return
        show = lt2.show_wallets()
        hidden = lt2.not_shown() if show else set()
        for w, ts in rows[:HK.FIRST_N]:
            prior = None
            if fc is not None:
                n, x2, dead = fc.execute("SELECT COUNT(*), COALESCE(SUM(x2), 0), COALESCE(SUM(dead), 0) FROM rec "
                                         "WHERE wallet=? AND fin_ts < ? AND pool != ?", (w, created, pool)).fetchone()
                prior = {"n": int(n), "x2": int(x2), "dead": int(dead)}
                if n >= HK.GOOD_PRIOR_N:
                    out["with_record"] += 1
                    out["good"] += int(x2 / n >= HK.GOOD_PRIOR_X2)
                if n >= HK.DEAD_PRIOR_N:
                    out["dead_rec"] += int(dead / n >= HK.DEAD_PRIOR_SHARE)
            out["buyers"].append({"wallet": w if show and HK._listable(w, hidden) else None,
                                  "after_s": max(0, int(ts) - int(created)), "prior": prior})
        out["state"] = "ok"
        out["records"] = fc is not None
        # 28.12.: the weeks that count here began before that; a random sample when some of them did (longtail/lt2.uzorak)
        uz = lt2.uzorak(con, 0, created - WINDOW_H * 3600) if con is not None else []
        if uz:
            out["random"] = uz
    finally:
        if fc is not None:
            fc.close()


# ---------- LT2: rug in the first 6 hours, similar tokens later ------------------------------------------------------------
# Read from the tracker's row and from summary()["lt2"]: no outside call. Nothing here without longtail.lt2.

RUG_H = 6.0                                           # the rug rule looks at the first 6 hours after graduation
LONG_CPS = (("720", 30), ("1440", 60), ("2160", 90))  # the contract's checkpoint keys (hours) and their days
WHERE_BANDS = ("lt30k", "30to50k", "50to100k", "100to250k", "250kto1m", "ge1m")


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def _rugs_later(d_lt2, minutes):
    """Of 100 measured rugs, how many came later than `minutes` after graduation (from the contract's 21 evenly
    spaced quantiles of the crash minute), or None when too few rugs are measured or the list is not as agreed."""
    rm = ((d_lt2 or {}).get("deaths") or {}).get("rug_minutes") if isinstance(d_lt2, dict) else None
    q = (rm or {}).get("q") if isinstance(rm, dict) else None
    from ui import longtailpub as LT
    if not isinstance(q, list) or len(q) != 21 or not all(_number(v) for v in q) or sorted(q) != q \
            or not _number(rm.get("total")) or rm["total"] < LT.MIN_GROUP:
        return None
    if minutes < q[0]:
        return 100
    if minutes >= q[-1]:
        return 0
    below = 0.0
    for i in range(20):
        a, b = q[i], q[i + 1]
        if minutes >= b:
            below = (i + 1) / 20
        elif minutes >= a:
            below = (i + (minutes - a) / (b - a)) / 20
            break
    return max(0, min(100, int(round(100 * (1 - below)))))


def _rug(res, db, d_lt2):
    """res["rug"] = {"state": "rug" | "none" | "young" | "unknown", "minute", "later"} from the tracker's row.
    "young": the token has not finished its first 6 hours and has no rug so far; "unknown": not measured (also every
    token outside the store). `later`: of 100 measured rugs, how many came after this token's present age."""
    if _lt2() is None:
        return
    row = db if isinstance(db, dict) and db.get("_lt2") else {}
    flag, minute, age = row.get("rug"), row.get("crash_min"), res.get("age_h")
    out = {"state": "unknown", "minute": None, "later": None}
    if flag is True:
        out["state"] = "rug"
        if _number(minute) and 0 <= minute <= RUG_H * 60:
            out["minute"] = int(minute)
    elif age is not None and age < RUG_H:
        out["state"], out["later"] = "young", _rugs_later(d_lt2, age * 60)
    elif flag is False:
        out["state"] = "none"
    res["rug"] = out


def _similar_long(res, d_lt2):
    """res["similar_long"]: graduations of the same launchpad and starting value, from summary()["lt2"]["similar"]:
    alive after 30, 60 and 90 days (ripe points only, each with its band), the share that were rugs in their first 6
    hours, and at which market value they were just before the crash. Small groups give nothing."""
    from ui import longtailpub as LT
    if _lt2() is None or not isinstance(d_lt2, dict) or not res.get("fate"):
        return
    b = LT._bucket_fdv(res.get("_fdv0"))
    g = (d_lt2.get("similar") or {}).get(f"{res.get('launchpad')}|{b}") if b else None
    if not isinstance(g, dict) or not _number(g.get("n")) or g["n"] < LT.MIN_GROUP:
        return
    days = []
    for k, d in LONG_CPS:
        v = [(g.get(x) or {}).get(k) if isinstance(g.get(x), dict) else None for x in ("cp", "lo", "hi")]
        if (g.get("ripe") or {}).get(k) is True and all(_number(x) for x in v) and 0 <= v[1] <= v[0] <= v[2] <= 1:
            days.append({"d": d, "s": v[0], "lo": v[1], "hi": v[2]})
    where, wr = None, g.get("where_rug")
    if isinstance(wr, list) and len(wr) == len(WHERE_BANDS) and all(_number(x) and x >= 0 for x in wr) \
            and sum(wr) >= LT.MIN_GROUP:
        where = {"n": int(sum(wr)), "bands": [int(x) for x in wr], "top": max(range(len(wr)), key=lambda i: wr[i])}
    rug = None
    if _number(g.get("n_rug_known")) and g["n_rug_known"] >= LT.MIN_GROUP and _number(g.get("rug_share")) \
            and 0 <= g["rug_share"] <= 1:
        rug = {"share": g["rug_share"], "n": int(g["n_rug_known"])}
    res["similar_long"] = {"bucket": b, "n": int(g["n"]), "days": days, "rug": rug, "where": where}


# ---------- the check ---------------------------------------------------------------------------------------------------

def _blank(now):
    return {"state": None, "mint": None, "pool": None, "launchpad": None, "name": None, "created_ts": None,
            "age_h": None, "in_sample": False, "fate": None, "path": [], "path_src": None, "cond": [], "similar": None,
            "first_buyers": None, "solana": {"error": "unavailable"}, "liq_usd": None, "limited": None,
            "sample": None, "note": None, "fdv0": None, "creator": None, "rug": None, "similar_long": None,
            "first10": None, "calls": {"cg": 0, "rpc": 0, "cached": False}, "checked_ts": int(now)}


def _valid(text):
    s = (text or "").strip() if isinstance(text, str) else ""
    if not ADDR_RE.fullmatch(s):
        return None
    try:
        return s if len(PC.b58decode(s)) == 32 else None
    except ValueError:
        return None


def _thin_path(p0, pts):
    if not p0 or not pts:
        return []
    # 8.12. (HK-PLUS-GRAF review): a re-read without a price is unknown, not a fall to zero (analyze.fate skips it and
    # the chart drew it as a crash); a pool that is gone is stored as price 0 and stays
    keep = [x for x in pts if x[1] is not None]
    if len(keep) > PATH_MAX:
        keep = [keep[int(i * len(keep) / (PATH_MAX - 1))] for i in range(PATH_MAX - 1)] + [keep[-1]]
    return [(round(a, 3), round(p / p0, 4)) for a, p, _v in keep]


LONG_DAYS = (90, 60, 30)   # LT2: day candles carry the tracker's rule past 7 days (the headline names the last reached)


def _fill_fate(res, p0, pts, fdv0, row=None):
    """res["fate"] and res["path"]. `row` from longtail.lt2 (a "_lt2" row) decides the fate (its rule, its peak); the
    path for the small chart is always the hourly one of the first 7 days."""
    from longtail import analyze as A
    res["_fdv0"] = fdv0
    lt = isinstance(row, dict) and row.get("_lt2")
    if lt:
        ev, last, peak = row.get("event"), row.get("last"), row.get("peak_x")
        if last is None:
            return
    else:
        if not (p0 and pts and A.is_grad(fdv0)):
            return
        ev, last, peak = A.fate(p0, pts)
    now_p = next((p for _a, p, _v in reversed(pts or ()) if p is not None), None) if p0 else None
    res["fate"] = {"dead": ev is not None, "dead_after_h": round(ev, 2) if ev is not None else None,
                   "peak_x": round(peak or 1.0, 2), "now_x": round(now_p / p0, 3) if now_p else None}
    if lt:
        # alive past 30 / 60 / 90 days: only from day points (a row without them stops at its hourly path)
        long = bool(row.get("long"))
        res["fate"]["long"] = long
        res["fate"]["alive_d"] = next((d for d in LONG_DAYS if ev is None and long and last >= d * 24), None)
    res["path"] = _thin_path(p0, pts)


def _reset_keep(res, now, state):
    """invalid / not_token / unavailable without a confirmed mint: nothing that came from the input stays."""
    out = _blank(now)
    out.update(state=state, calls=res["calls"], limited=res.get("limited"), note=res.get("note"))
    return out


def check(text=None, *, pool=None, con=None, now=None, client=None, ua="", fetch=None):
    """The result dict (see the module docstring and STATES). Never raises for bad input or a dead network.
    `text` is what the user pasted; `pool=` is a pool address from our own links (resolved only in the database)."""
    now = float(now if now is not None else time.time())
    fetch = fetch or _urlopen
    deadline = time.monotonic() + TOTAL_S
    with _lock:
        _roll(now)
        _st["n"]["checks"] += 1
    res = _blank(now)
    addr = _valid(pool if pool is not None else text)
    if addr is None:
        res["state"] = "invalid"
        return _finish(res)
    own = con is None
    if own:
        from ui import longtailpub as LT
        con = LT._ro()
    try:
        return _finish(_check(res, addr, pool is not None, con, now, client, ua, fetch, deadline))
    except Exception:  # noqa: BLE001 - a check never breaks the page; nothing about the input is kept
        return _finish(_reset_keep(res, now, "unavailable"))
    finally:
        if own and con is not None:
            try:
                con.close()
            except Exception:  # noqa: BLE001
                pass
        _count_calls(res["calls"]["cg"])   # after the read-only connection is closed and the two-at-a-time slot
        # is free


def _cached(mint, now):
    with _lock:
        ent = dict(_st["cache"].get(mint) or {})
    cg = ent["cg"][1] if ent.get("cg") and now - ent["cg"][0] < CACHE_S else None
    rpc, read_ts = (ent["rpc"][1], ent["rpc"][0]) if ent.get("rpc") and now - ent["rpc"][0] < RPC_CACHE_S \
        else (None, None)
    return cg, rpc, read_ts


def _store(mint, now, cg=None, rpc=None):
    with _lock:
        c = _st["cache"]
        if len(c) > 2000:
            c.clear()
        e = c.setdefault(mint, {})
        if cg is not None:
            e["cg"] = (now, cg)
        if rpc is not None:
            e["rpc"] = (now, rpc)


def _keep_read(mint, now, sol):
    """Remember the Solana part of a read the node answered, for a confirmed token only (what the result shows of it:
    slot, curve, programs, authority flags; no address). At most LAST_READ_N tokens, the oldest read leaves first."""
    with _lock:
        d = _st["last"]
        d.pop(mint, None)
        d[mint] = (now, dict(sol))
        while d and (len(d) > LAST_READ_N or not 0 <= now - next(iter(d.values()))[0] <= LAST_READ_S):
            d.popitem(last=False)


def _kept_read(mint, now):
    """(time of the read, its Solana part) of the last answered read of this token, or None when there is none or
    it is older than LAST_READ_S."""
    with _lock:
        e = _st["last"].get(mint)
    return (e[0], dict(e[1])) if e and 0 <= now - e[0] <= LAST_READ_S else None


def _check(res, addr, by_pool, con, now, client, ua, fetch, deadline):
    from ui import longtailpub as LT
    if by_pool:   # our own links: the token comes only from the pools table, never from outside
        rows = LT._q(con, "SELECT token FROM pools WHERE pool=?", addr) if con is not None else []
        if not rows or not rows[0][0]:
            res.update(state="not_indexed", note="pool_unknown")
            return res
        mint = rows[0][0]
    else:
        mint = addr
    db = _db_token(con, mint) if con is not None else None
    cg_part, rpc_part, read_ts = _cached(mint, now)   # read_ts: when the Solana part of the cache was read
    top5 = None
    used_cache = rpc_part is not None or (db is None and cg_part is not None)

    if db is not None:
        res.update(state="graduated", mint=mint, pool=db["pool"], launchpad=db["launchpad"], name=db["name"],
                   created_ts=db["created_ts"], in_sample=True)
        top5, res["liq_usd"] = _db_extra(con, db["pool"])
        _fill_fate(res, db["_p0"], db["_pts"], db["fdv0"] or (db["_p0"] or 0) * 1e9, row=db)
        res["path_src"] = db["_src"] if res["path"] else None
    outside = _db_outside(con, mint) if db is None and con is not None else None
    if outside:     # counted, not followed: that it graduated and when is known, its price is read below, for free
        res.update(outside, state="graduated", mint=mint, outside=True)
    need_cg = db is None and cg_part is None
    need_rpc = rpc_part is None

    # gates: breakers, bot, daily cap, per visitor, two at a time
    acquired = False
    if need_cg and _brk_open("cg", now):
        need_cg, res["limited"] = False, "paused"
    if need_rpc and _brk_open("rpc", now):
        need_rpc, res["limited"] = False, "paused"
    if need_cg or need_rpc:
        why = _gate(client, ua, now)
        if why is None and not _sem.acquire(blocking=False):
            why = "busy"
            _ungate(client, now)   # nothing went out: a busy answer does not use the day's cap or the visitor's hour
        if why is None:
            acquired = True
        else:
            _count("refused")
            res["limited"] = why
            need_cg = need_rpc = False
    try:
        if need_cg:
            try:
                try:
                    cg_part = _live_cg(mint, fetch, deadline, now, res["calls"], free=bool(outside))
                    if cg_part.get("candles_fail") is not None:
                        if cg_part["candles_fail"]:
                            _brk_note("cg", False, now)
                    else:
                        _brk_note("cg", True, now)
                except _Fail as e:
                    if e.brk:
                        _brk_note("cg", False, now)
                    cg_part = None
            finally:   # a request that went out is counted even when its answer could not be read (malformed data)
                _count("cg", res["calls"]["cg"])
                _pend_add(now, res["calls"]["cg"])   # 8.12.: into the tracker's call counter (job "check")
        if db is None and cg_part is not None:
            if cg_part["cand"] == "graduated":
                from longtail import collect as C
                s, p0 = cg_part["snap"], cg_part.get("p0")
                res.update(state="graduated", mint=mint, pool=s["pool"], launchpad=C.launchpad_of(s),
                           name=s["name"], created_ts=cg_part["created"], liq_usd=s["liq"])
                _fill_fate(res, p0, cg_part.get("pts"), (p0 or 0) * 1e9)
                res["path_src"] = "candles" if res["path"] else None   # the one ohlcv/hour call
            elif not outside:
                res["state"] = cg_part["cand"]
                if cg_part.get("token_seen"):
                    res["mint"], res["name"] = mint, cg_part.get("name")
                if cg_part["cand"] == "on_curve":
                    res["launchpad"] = "pump.fun"
        if need_rpc:
            curve = None
            if res["launchpad"] in (None, "pump.fun"):
                try:
                    curve = PC.curve_address(mint)
                except ValueError:
                    curve = None
            try:
                rpc_part = _live_rpc(mint, res["pool"], curve, fetch, deadline, res["calls"])
                _brk_note("rpc", True, now)
            except _Fail as e:
                if e.brk:
                    _brk_note("rpc", False, now)
                rpc_part = None
            _count("rpc", res["calls"]["rpc"])
    finally:
        if acquired:
            _sem.release()

    # Solana decides what CoinGecko could not
    if rpc_part is not None:
        if not rpc_part["is_mint"]:   # a wallet or any other account: nothing of it is kept, cached or shown
            out = _reset_keep(res, now, "not_token")
            out["solana"] = {"slot": rpc_part["slot"]}
            out["calls"]["cached"] = used_cache
            return out
        res["mint"] = mint
        res["solana"] = {k: rpc_part[k] for k in ("slot", "curve", "pool_program", "mint_auth", "freeze_auth",
                                                   "risky_ext", "token_program")}
        if need_rpc:
            _keep_read(mint, now, res["solana"])
        else:   # the check's short memory (RPC_CACHE_S): not read in this answer, so it carries its own time
            res["solana"].update(read_ts=int(read_ts), reused="recent")
        cv = rpc_part.get("curve")
        if db is None and res["state"] in (None, "not_indexed", "on_curve"):
            if cv == "open":
                res.update(state="on_curve", launchpad="pump.fun")
            elif cv == "complete" and res["state"] is not None:   # CoinGecko answered: it has no PumpSwap pool yet
                res.update(state="not_indexed", launchpad="pump.fun")
    if res["state"] is None:
        res["state"] = "busy" if res.get("limited") == "busy" else "unavailable"
    if res["state"] in ("unavailable", "busy") and not res["mint"]:
        out = _reset_keep(res, now, res["state"])
        out["calls"]["cached"] = used_cache
        return out
    if rpc_part is None:
        # 14.12. (judge check, second round): no Solana read in this answer. The last answered read of this token,
        # at most LAST_READ_S old, is shown with its own time. It comes after the state is settled: an earlier read
        # never decides whether the token is on the curve or graduated. "no_answer": a request went out just now and
        # the node did not answer it; "earlier": none was sent (reads paused, a limit, no time left).
        kept = _kept_read(mint, now)
        if kept:
            res["solana"] = dict(kept[1], read_ts=int(kept[0]),
                                 reused="no_answer" if res["calls"]["rpc"] else "earlier")

    if res["mint"]:   # cache only what is confirmed as a token (a pasted wallet never enters the cache)
        keep_cg = need_cg and cg_part is not None and cg_part["cand"] in ("graduated", "not_launchpad") \
            and cg_part.get("candles_fail") is None
        _store(mint, now, cg=cg_part if keep_cg else None, rpc=rpc_part if need_rpc else None)
    res["calls"]["cached"] = used_cache
    if res["state"] == "graduated" and res["created_ts"]:
        res["age_h"] = round(max(0.0, (now - res["created_ts"]) / 3600), 3)
        data = _cohort(res, top5)
        d_lt2 = (data or {}).get("lt2")
        for key, fill in (("creator", lambda: _creator(res, con, db, rpc_part, d_lt2)),
                          ("rug", lambda: _rug(res, db, d_lt2)),
                          ("similar_long", lambda: _similar_long(res, d_lt2)),
                          ("first10", lambda: _first10(res, con))):   # 10.12. (Helius plan)
            try:   # LT2: database and summary only, never a call; a failure leaves the answer as it was
                fill()
            except Exception:  # noqa: BLE001
                res[key] = None
    return res


def _finish(res):
    if res["calls"]["cached"] and not res["calls"]["cg"] and not res["calls"]["rpc"]:
        _count("cached")
    fdv0 = res.pop("_fdv0", None)   # 8.12. (HK-PLUS-PROVJERA): the page's facts row shows FDV at graduation and now
    res["fdv0"] = round(fdv0, 2) if fdv0 and res.get("fate") else None
    return res


# ---------- text ----------------------------------------------------------------------------------------------------

T = {
    "en": {
        "invalid": "That is not a Solana token address.",
        "not_token": "That is not a token address. Only token addresses get an answer.",
        "not_launchpad": "The tracker measures pump.fun, letsbonk and bags graduations; this token is not one.",
        "not_indexed": "CoinGecko has no pool for this token yet. Try again in a minute.",
        "not_indexed_grad": "Graduated on Solana, but CoinGecko has no pool for it yet. Try again in a minute.",
        "on_curve": "Still on the pump.fun bonding curve{slot}.",
        "on_curve_slot": " (read from the pump.fun program on Solana, slot {slot})",
        "unavailable": "Live data is unavailable right now. Try again in a few minutes.",
        "paused_day": "Live data is paused for today, and this token is not in the tracker's sample.",
        "busy": "Busy right now. Try again in a minute.",
        "grad": "Graduated from {lp} {ago} ago",
        "alive": "still alive by the tracker's rule",
        "dead": "counted as dead by the tracker's rule after {h}",
        "now_peak": "now {now}x its graduation price, peak {peak}x",
        "end_peak": "{now}x its graduation price at 7 days, peak {peak}x",
        "now_peak_odd": "now {now}x its graduation price, unusually high peak, see the chart",
        "end_peak_odd": "{now}x its graduation price at 7 days, unusually high peak, see the chart",
        "now_peak_odd_nc": "now {now}x its graduation price, unusually high peak",
        "end_peak_odd_nc": "{now}x its graduation price at 7 days, unusually high peak",
        "past": "past the tracker's 7-day window",
        "alive_7d": "it was still alive at 7 days by the tracker's rule",
        "alive_d": "still alive after {d} days by the tracker's rule",
        "not_sample": "not yet in the tracker's sample",
        # 28.12.: a graduation outside the random sample (longtail/vlastiti.py): counted, its price not followed
        "outside": "outside the tracker's random sample",
        "cond": "Of {lp} graduations still alive at {age}, {parts}. Sample: {sample}.",
        "cond_part": "{p} were still alive at {to} (n = {n} still followed at {to})",
        "and": " and ",
        # 14.12. (judge check): n is the size of the group; each share is counted from when we first saw each one
        "sim": "Graduations with a similar start ({lp}, {b} at graduation): {parts} ({n} similar graduations, each "
               "counted from when we first saw it; {sample}).",
        "sim24": "{p} were alive after a day",
        "sim168": "{p} after 7 days",
        "sample": "{lp} graduations tracked since {d}",
        "sample_nod": "{lp} graduations the tracker measured",
        "sample_uz": ", a random sample {kad}",
        "sol": "Read from Solana now (slot {slot}): {what}{auth}.",
        # 14.12. (judge check, second round): a read that was not made in this answer says when it was made
        "sol_at": "Read from Solana at {at} UTC (slot {slot}), {ago}: {what}{auth}.",
        "sol_ago_s": "{n} s ago", "sol_ago_min": "{n} min ago",
        "sol_no_answer": "The Solana node did not answer just now.",
        "sol_curve_complete": "the pump.fun bonding curve is complete",
        "sol_curve_open": "the token is still on the pump.fun bonding curve",
        "sol_curve_unknown": "the bonding-curve account could not be read",
        "sol_pool_pumpswap": "the pool is an account of the PumpSwap program",
        "sol_pool_other": "the pool belongs to another program",
        "sol_mint": "the mint account is a {prog} mint",
        "sol_join": "; ",
        "auth_ok": "; mint and freeze authority revoked",
        "auth_mint": "; mint authority still set (more tokens can be created)",
        "auth_freeze": "; freeze authority still set (holders can be frozen)",
        "risky": "; Token-2022 features that let the issuer move, freeze or tax tokens: {ext}",
        "sol_na": "Solana read unavailable right now.",
        "sol_paused": "Live Solana read is paused for today.",
        "top5_hi": "The 5 largest buyers of the first 30 minutes took {s} of the buying: more concentrated than "
                   "{p} of the graduations we measured.",
        "top5_lo": "The 5 largest buyers of the first 30 minutes took {s} of the buying: less concentrated than "
                   "{p} of the graduations we measured.",
        "d24": "24 h", "d168": "7 days",
        # LT2: who launched it (the wording says where the address comes from)
        "cr_h": "Who launched it",
        "cr_gt": "Launched by {w}.",
        "cr_curve": "Creator wallet on pump.fun (receives the creator fees): {w}.",
        "cr_other": "Creator wallet: {w}.",
        "cr_hidden": "The creator wallet is known; its address is not shown.",
        "cr_unknown": "Creator not known yet.",
        "cr_first": "The first graduation we tracked from this wallet.",
        "cr_first_out": "No earlier graduation we tracked from this wallet.",
        "cr_n1": "1 earlier graduation we tracked from this wallet.",
        "cr_n": "{n} earlier graduations we tracked from this wallet.",
        "cr_out": "Outside our random sample, so we do not follow their price: {k}.",
        "cr_died": "Died within a day: {x} of {m}{base}.",
        "cr_base": " (all graduations of the same months: about {y} of {m})",
        "cr_base_uz": " (all followed graduations of the same months: about {y} of {m})",
        "cr_rugs": "Rug in the first 6 hours: {z} of {k} measured.",
        "cr_alive": "Alive at 7 days: {w} of {o}.",
        "cr_span": "Graduated from {a} to {b}.",
        "cr_span1": "Graduated {a}.",
        "cr_span_day": "All graduated on {a}.",
        "cr_f_rug": "rug in its first 6 hours", "cr_f_slow": "dead", "cr_f_alive": "alive at 7 days",
        "cr_f_young": "alive, younger than 7 days",
        "cr_grad": "graduated {d}",
        "cr_note": "Facts only (counts and dates). This is not an accusation; check the wallet on the block explorer.",
        "cr_method": "How we count",
        "r_creator": "Earlier graduations we tracked from the same wallet: {n}. Died within a day: {x} of {m}{base}.",
        # LT2: the rug rule in plain words (the same words as the tracker's method)
        "rug_at": "Rug at minute {m}: in its first 6 hours it fell 80% or more within 5 minutes and never came "
                  "back to half.",
        "rug_yes": "Rug: in its first 6 hours it fell 80% or more within 5 minutes and never came back to half.",
        "rug_no": "No rug in its first 6 hours.",
        "rug_young": "Too early: younger than 6 hours.",
        "rug_later": "About {n} of 100 rugs we measured came later than this token's age.",
        "rug_unknown": "Rug in its first 6 hours: not measured.",
        # LT2: similar tokens after 30, 60 and 90 days, and where they rugged
        "sl_h": "Similar tokens later",
        "sl_days": "Graduations with a similar start ({lp}, {b} at graduation) still alive: {parts}; n = {n} "
                   "graduations.",
        "sl_part": "after {d} days about {p} ({band})",
        "sl_note": "After 7 days: graduations we found later, counted from the day we found them.",
        "sl_fill": "Graduations with a similar start ({lp}, {b} at graduation) after 30, 60 and 90 days: being "
                   "filled.",
        "sl_rug": "{p} of them were rugs in their first 6 hours (n = {n} seen live, first 6 hours measured).",
        "sl_where": "Where similar tokens rugged: most often at a market value of {band} just before the crash "
                    "({k} of {n} rugs in their first 6 hours).",
        "sl_th_band": "Market value just before the crash", "sl_th_n": "Rugs", "sl_th_share": "Share",
        "sl_b0": "under $30k", "sl_b1": "$30k to $50k", "sl_b2": "$50k to $100k", "sl_b3": "$100k to $250k",
        "sl_b4": "$250k to $1M", "sl_b5": "$1M or more",
        # 10.12. (Helius plan): the first buyers after graduation (owner, 9.12.: addresses as facts with an explorer
        # link, thresholds as past measurements)
        "fb_h": "First buyers after graduation",
        "fb_lead": "The first {n} wallets that bought in the graduation pool, in order, with each one's earlier "
                   "record: graduations in our data where the same wallet was also among the first {k} buyers and "
                   "whose first week had ended before this token graduated.",
        "fb_uz": " Of the graduations {kad} only our random sample is in these records, so a wallet can have more "
                 "earlier tokens than the table shows.",
        "fb_th": "Wallet|First buy|Earlier tokens|Reached 2×|Died in their first week",
        "fb_hidden": "address not shown",
        "fb_sum": "{k} of these {n} wallets had {m} or more earlier tokens: for {g} of them half or more reached 2×, "
                  "for {d} of them {p} or more died.",
        "fb_sum_none": "None of these {n} wallets had {m} or more earlier tokens in our data.",
        "fb_src_trades": "Read from every trade of the first 30 minutes (CoinGecko).",
        "fb_src_gecko": "Read from the pool's trades back to the graduation (CoinGecko).",
        "fb_src_helius": "Read from Solana's transaction history from the moment the pool opened.",
        "fb_src_chain": "Read from Solana's transaction history from the moment the pool opened.",
        "fb_none": "The first buyers of this graduation are not in our data yet.",
        "fb_empty": "The read of this graduation's first trades found no buys.",
        "fb_norec": "Earlier records are added with the next analysis run.",
        "fb_note": "Facts from our data with explorer links. No wallet is labelled, and a past record says nothing "
                   "certain about this token.",
        "fb_s": "+{n} s", "fb_min": "+{n} min", "fb_hr": "+{n} h",
    },
    "hr": {
        "invalid": "To nije adresa Solana tokena.",
        "not_token": "To nije adresa tokena. Odgovor dobivaju samo adrese tokena.",
        "not_launchpad": "Tracker mjeri bondanja s pump.funa, letsbonka i bagsa; ovaj token nije bondao ni s jednog "
                         "od njih.",
        "not_indexed": "CoinGecko još nema pool za ovaj token. Pokušaj ponovno za minutu.",
        "not_indexed_grad": "Na Solani je bondao, ali CoinGecko još nema njegov pool. Pokušaj ponovno za minutu.",
        "on_curve": "Još je na pump.fun bonding krivulji{slot}.",
        "on_curve_slot": " (pročitano iz pump.fun programa na Solani, slot {slot})",
        "unavailable": "Podaci uživo trenutno nisu dostupni. Pokušaj ponovno za nekoliko minuta.",
        "paused_day": "Podaci uživo pauzirani su za danas, a ovaj token nije u uzorku trackera.",
        "busy": "Trenutno je zauzeto. Pokušaj ponovno za minutu.",
        "grad": "Bondao s launchpada {lp} prije {ago}",
        "alive": "po pravilu trackera još je živ",
        "dead": "po pravilu trackera računa se mrtvim nakon {h}",
        "now_peak": "sada {now}x cijene pri bondanju, vrh {peak}x",
        "end_peak": "{now}x cijene pri bondanju nakon 7 dana, vrh {peak}x",
        "now_peak_odd": "sada {now}x cijene pri bondanju, neobično visok vrh, pogledaj graf",
        "end_peak_odd": "{now}x cijene pri bondanju nakon 7 dana, neobično visok vrh, pogledaj graf",
        "now_peak_odd_nc": "sada {now}x cijene pri bondanju, neobično visok vrh",
        "end_peak_odd_nc": "{now}x cijene pri bondanju nakon 7 dana, neobično visok vrh",
        "past": "izvan je trackerova prozora od 7 dana",
        "alive_7d": "po pravilu trackera bio je živ i nakon 7 dana",
        "alive_d": "po pravilu trackera živ je i nakon {d} dana",
        "not_sample": "još nije u uzorku trackera",
        "outside": "nije u slučajnom uzorku trackera",
        "cond": "Od bondanja s launchpada {lp} koja su bila živa u dobi od {age}, {parts}. Uzorak: {sample}.",
        "cond_part": "{p} ih je bilo živo i nakon {to} (n = {n} još praćenih u dobi od {to})",
        "and": " i ",
        "sim": "Bondanja sa sličnim početkom ({lp}, {b} pri bondanju): {parts} (sličnih bondanja: {n}, svako "
               "brojeno od trenutka kad smo ga prvi put vidjeli; {sample}).",
        "sim24": "{p} ih je bilo živo nakon jednog dana",
        "sim168": "{p} nakon 7 dana",
        "sample": "bondanja s launchpada {lp} praćena od {d}",
        "sample_nod": "bondanja s launchpada {lp} koja je tracker izmjerio",
        "sample_uz": ", a {kad} slučajan uzorak",
        "sol": "Pročitano sa Solane upravo sada (slot {slot}): {what}{auth}.",
        "sol_at": "Pročitano sa Solane u {at} UTC (slot {slot}), {ago}: {what}{auth}.",
        "sol_ago_s": "prije {n} s", "sol_ago_min": "prije {n} min",
        "sol_no_answer": "Solana čvor upravo sada nije odgovorio.",
        "sol_curve_complete": "pump.fun bonding krivulja je završena",
        "sol_curve_open": "token je još na pump.fun bonding krivulji",
        "sol_curve_unknown": "račun bonding krivulje nije se mogao pročitati",
        "sol_pool_pumpswap": "pool je račun PumpSwap programa",
        "sol_pool_other": "pool pripada drugom programu",
        "sol_mint": "mint račun je {prog} mint",
        "sol_join": "; ",
        "auth_ok": "; ovlasti za izdavanje i zamrzavanje su ukinute",
        "auth_mint": "; ovlast za izdavanje još postoji (mogu se stvoriti novi tokeni)",
        "auth_freeze": "; ovlast za zamrzavanje još postoji (vlasnicima se tokeni mogu zamrznuti)",
        "risky": "; Token-2022 mogućnosti kojima izdavatelj može micati, zamrzavati ili oporezivati tokene: {ext}",
        "sol_na": "Čitanje sa Solane trenutno nije dostupno.",
        "sol_paused": "Čitanje sa Solane uživo pauzirano je za danas.",
        "top5_hi": "5 najvećih kupaca prvih 30 minuta uzelo je {s} kupnji: koncentriranije nego {p} izmjerenih "
                   "bondanja.",
        "top5_lo": "5 najvećih kupaca prvih 30 minuta uzelo je {s} kupnji: manje koncentrirano nego {p} "
                   "izmjerenih bondanja.",
        "d24": "24 h", "d168": "7 dana",
        "cr_h": "Tko ga je lansirao",
        "cr_gt": "Lansirao ga je novčanik {w}.",
        "cr_curve": "Novčanik kreatora na pump.funu (prima naknade kreatora): {w}.",
        "cr_other": "Novčanik kreatora: {w}.",
        "cr_hidden": "Novčanik kreatora je poznat; adresa se ne prikazuje.",
        "cr_unknown": "Kreator još nije poznat.",
        "cr_first": "Prvo bondanje ovog novčanika koje smo pratili.",
        "cr_first_out": "Nema ranijeg bondanja ovog novčanika koje smo pratili.",
        "cr_n1": "Ranija bondanja ovog novčanika koja smo pratili: 1.",
        "cr_n": "Ranija bondanja ovog novčanika koja smo pratili: {n}.",
        "cr_out": "Izvan našeg slučajnog uzorka, pa im cijenu ne pratimo: {k}.",
        "cr_died": "Umrlo unutar jednog dana: {x} od {m}{base}.",
        "cr_base": " (sva bondanja istih mjeseci: oko {y} od {m})",
        "cr_base_uz": " (sva praćena bondanja istih mjeseci: oko {y} od {m})",
        "cr_rugs": "Rug u prvih 6 sati: {z} od {k} izmjerenih.",
        "cr_alive": "Živo nakon 7 dana: {w} od {o}.",
        "cr_span": "Bondala su od {a} do {b}",
        "cr_span1": "Bondalo je {a}",
        "cr_span_day": "Sva su bondala {a}",
        "cr_f_rug": "rug u prvih 6 sati", "cr_f_slow": "mrtav", "cr_f_alive": "živ nakon 7 dana",
        "cr_f_young": "živ, mlađi od 7 dana",
        "cr_grad": "bondao {d}",
        "cr_note": "Samo činjenice (brojevi i datumi). Ovo nije optužba; provjeri novčanik na exploreru.",
        "cr_method": "Kako brojimo",
        "r_creator": "Ranija bondanja istog novčanika koja smo pratili: {n}. Umrlo unutar jednog dana: {x} od "
                     "{m}{base}.",
        "rug_at": "Rug u {m}. minuti: u prvih 6 sati pao je 80 % ili više unutar 5 minuta i nije se vratio na "
                  "polovicu.",
        "rug_yes": "Rug: u prvih 6 sati pao je 80 % ili više unutar 5 minuta i nije se vratio na polovicu.",
        "rug_no": "Bez ruga u prvih 6 sati.",
        "rug_young": "Prerano: mlađi je od 6 sati.",
        "rug_later": "Oko {n} od 100 izmjerenih rugova dogodilo se kasnije od sadašnje dobi ovog tokena.",
        "rug_unknown": "Rug u prvih 6 sati: nije izmjereno.",
        "sl_h": "Slični tokeni kasnije",
        "sl_days": "Bondanja sa sličnim početkom ({lp}, {b} pri bondanju) koja su još živa: {parts}; n = {n} "
                   "bondanja.",
        "sl_part": "nakon {d} dana oko {p} ({band})",
        "sl_note": "Nakon 7 dana: bondanja koja smo pronašli kasnije, brojana od dana kad smo ih pronašli.",
        "sl_fill": "Bondanja sa sličnim početkom ({lp}, {b} pri bondanju) nakon 30, 60 i 90 dana: podaci se pune.",
        "sl_rug": "{p} ih je doživjelo rug u prvih 6 sati (n = {n} viđenih uživo, s izmjerenih prvih 6 sati).",
        "sl_where": "Gdje su slični tokeni doživjeli rug: najčešće pri tržišnoj vrijednosti {band} neposredno prije "
                    "pada ({k} od {n} rugova u prvih 6 sati).",
        "sl_th_band": "Tržišna vrijednost neposredno prije pada", "sl_th_n": "Rugovi", "sl_th_share": "Udio",
        "sl_b0": "ispod 30k $", "sl_b1": "30k do 50k $", "sl_b2": "50k do 100k $", "sl_b3": "100k do 250k $",
        "sl_b4": "250k do 1M $", "sl_b5": "1M $ ili više",
        "fb_h": "Prvi kupci nakon bondanja",
        "fb_lead": "Prvih {n} novčanika koji su kupili u poolu nakon bondanja, redom, i ranija povijest svakog od njih: "
                   "bondanja u našim podacima u kojima je isti novčanik također bio među prvih {k} kupaca i čiji je "
                   "prvi tjedan završio prije nego što je ovaj token bondao.",
        "fb_uz": " Iz razdoblja {kad} u toj je povijesti samo naš slučajni uzorak, pa novčanik može imati više ranijih "
                 "tokena nego što tablica pokazuje.",
        "fb_th": "Novčanik|Prva kupnja|Raniji tokeni|Doseglo 2×|Umrlo u prvom tjednu",
        "fb_hidden": "adresa nije prikazana",
        "fb_sum": "{k} od ovih {n} novčanika ima {m} ili više ranijih tokena: kod {g} je pola ili više doseglo 2×, "
                  "kod {d} je {p} ili više umrlo.",
        "fb_sum_none": "Nijedan od ovih {n} novčanika nema {m} ili više ranijih tokena u našim podacima.",
        "fb_src_trades": "Pročitano iz svih tradeova prvih 30 minuta (CoinGecko).",
        "fb_src_gecko": "Pročitano iz tradeova poola unatrag do bondanja (CoinGecko).",
        "fb_src_helius": "Pročitano iz povijesti transakcija na Solani od otvaranja poola.",
        "fb_src_chain": "Pročitano iz povijesti transakcija na Solani od otvaranja poola.",
        "fb_none": "Prvi kupci ovog bondanja još nisu u našim podacima.",
        "fb_empty": "Čitanje prvih tradeova ovog bondanja nije našlo nijednu kupnju.",
        "fb_norec": "Ranija povijest dodaje se sa sljedećim izračunom analize.",
        "fb_note": "Činjenice iz naših podataka s poveznicama na explorer. Nijedan novčanik nije označen, a prošla "
                   "povijest ne govori ništa sigurno o ovom tokenu.",
        "fb_s": "+{n} s", "fb_min": "+{n} min", "fb_hr": "+{n} h",
    },
}


def _fmt():
    from ui import longtailpub as LT
    return LT


def _x(v, lang):
    s = f"{v:.2f}" if v < 10 else f"{v:.1f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s if lang == "en" else s.replace(".", ",")


def _ago(h, lang):
    LT = _fmt()
    if h is None:
        return "–"
    return LT._hours(max(h, 1 / 60), lang)


def _kada(text, uz, lang):
    """A sentence with the times in which only a random sample was followed ({kad}, lt2.kada); "" when there are none."""
    if not uz:
        return ""          # without longtail.lt2 the check answers as before it existed
    from longtail import lt2
    return text.format(kad=lt2.kada(uz, lang, _fmt()._date))


def _sample(res, lang):
    LT, t = _fmt(), T[lang]
    s = res.get("sample") or {}
    lp = res.get("launchpad") or ""
    if s.get("first_ts"):   # the HR date keeps its dot ("od 15. 9. 2025."); a sentence that ends on it strips it
        return t["sample"].format(lp=lp, d=LT._date(s["first_ts"], lang)) + _kada(t["sample_uz"], s.get("random"), lang)
    return t["sample_nod"].format(lp=lp)


def headline(res, lang="en"):
    """One sentence: the result."""
    lang = "hr" if lang == "hr" else "en"
    t, st = T[lang], res.get("state")
    if st == "graduated":
        LT = _fmt()
        parts = [t["grad"].format(lp=res.get("launchpad") or "?", ago=_ago(res.get("age_h"), lang))]
        f = res.get("fate")
        past = (res.get("age_h") or 0) >= WINDOW_H
        # LT2: a row with day points was followed past the 7-day window, so the sentence does not call it "past" it;
        # neither a token that died inside the window (the window is no news next to its death, review N11)
        if past and not (f and (f.get("long") or f.get("dead"))):
            parts.append(t["past"])
        if f:
            if f["dead"]:
                parts.append(t["dead"].format(h=LT._hours(f["dead_after_h"], lang)))
            elif past and f.get("alive_d"):
                parts.append(t["alive_d"].format(d=f["alive_d"]))
            else:
                parts.append(t["alive_7d"] if past else t["alive"])
            if f.get("now_x") is not None:   # past the window the last measured price is the one at 7 days
                key = "end_peak" if past else "now_peak"
                if isinstance(f.get("peak_x"), (int, float)) and f["peak_x"] > PEAK_ODD_X:
                    # 9.12. (main session): an implausible peak (a bad candle) is not headlined as a number
                    key += "_odd" if len(res.get("path") or []) >= 2 else "_odd_nc"
                parts.append(t[key].format(now=_x(f["now_x"], lang), peak=_x(f["peak_x"], lang)))
        if not res.get("in_sample"):
            parts.append(t["outside" if res.get("outside") else "not_sample"])
        return ", ".join(parts) + "."
    if st == "on_curve":
        sol = res.get("solana") or {}
        # a read kept from an earlier check ("earlier", "no_answer") did not decide this state: its slot is not named
        slot = sol.get("slot") if sol.get("reused") in (None, "recent") else None
        return t["on_curve"].format(slot=t["on_curve_slot"].format(slot=_num(slot, lang)) if slot else "")
    if st == "not_indexed":
        return t["not_indexed_grad"] if (res.get("solana") or {}).get("curve") == "complete" else t["not_indexed"]
    if st == "unavailable" and res.get("limited") == "cap":
        return t["paused_day"]
    return t.get(st or "unavailable", t["unavailable"])


def _num(x, lang):
    return _fmt()._num(x, lang) if x is not None else "–"


def _sol_reason(res, lang):
    t, s = T[lang], res.get("solana") or {}
    if "slot" not in s or s.get("error"):
        if res.get("limited") == "cap":
            return t["sol_paused"], False
        return t["sol_na"], False
    bits = []
    if s.get("curve") in ("complete", "open", "unknown"):
        bits.append(t["sol_curve_" + s["curve"]])
    if s.get("pool_program"):
        bits.append(t["sol_pool_" + s["pool_program"]])
    if not bits and s.get("token_program"):
        bits.append(t["sol_mint"].format(prog="Token-2022" if s["token_program"] == "token-2022" else "SPL Token"))
    auth = ""
    if s.get("mint_auth"):
        auth += t["auth_mint"]
    if s.get("freeze_auth"):
        auth += t["auth_freeze"]
    if s.get("mint_auth") is False and s.get("freeze_auth") is False:
        auth = t["auth_ok"]
    if s.get("risky_ext"):
        auth += t["risky"].format(ext=", ".join(s["risky_ext"]))
    risky = bool(s.get("mint_auth") or s.get("freeze_auth") or s.get("risky_ext"))
    what = t["sol_join"].join(bits)
    if s.get("reused"):   # a read of an earlier check: the time it was made and how long ago, never "now"
        ts = s.get("read_ts") or 0
        age = max(0, int((res.get("checked_ts") or ts) - ts))
        ago = t["sol_ago_s"].format(n=age) if age < 60 else t["sol_ago_min"].format(n=age // 60)
        text = t["sol_at"].format(at=time.strftime("%H:%M:%S", time.gmtime(ts)), slot=_num(s.get("slot"), lang),
                                  ago=ago, what=what, auth=auth)
        return text + (" " + t["sol_no_answer"] if s["reused"] == "no_answer" else ""), risky
    return t["sol"].format(slot=_num(s.get("slot"), lang), what=what, auth=auth), risky


def _about(v, lang):
    """An expected count as a whole number, as the tracker's creators table prints it ("about 8 of 12")."""
    return _num(round(v), lang)


def _day(ts, lang):
    return _fmt()._date(ts, lang)   # the HR date ends with a dot ("27. 3. 2026."); HR sentences ending on it add none


def _counted(text, h):
    """A wallet's launches "we tracked" are ones "we counted" once some of them are outside the random sample."""
    return text.replace("we tracked", "we counted").replace("koja smo pratili", "koja smo izbrojili") if h.get("outside") else text


def _cr_base(res, h, m, lang):
    """How many of a wallet's m graduations would have died at the rate of the same months: of the followed ones once a random
    part is followed."""
    key = "cr_base_uz" if (res.get("sample") or {}).get("random") else "cr_base"
    return T[lang][key].format(y=_about(h["expected_died_24h"], lang), m=m)


def creator_lines(res, lang="en"):
    """The creator block as text for the page: {"who": sentence with "{w}" where the address goes (or without it),
    "wallet": the address or None, "facts": [sentences], "rows": [{"name", "pool", "text"}], "note": bool}, or None
    when the result has no creator part (not a graduation, or before LT2). Counts and dates only: no label, no rate
    the visitor would have to interpret without the rate of all graduations of the same months next to it."""
    lang = "hr" if lang == "hr" else "en"
    c, t = res.get("creator"), T[lang]
    if res.get("state") != "graduated" or not isinstance(c, dict):
        return None
    if not c.get("known"):
        return {"who": t["cr_unknown"], "wallet": None, "facts": [], "rows": [], "note": False}
    w = c.get("wallet")
    h = c.get("hist")
    if w and isinstance(h, dict) and h.get("n") and h.get("old_24h") and h.get("expected_died_24h") is None:
        # 9.12. (review F5): a wallet's deaths without the rate of all graduations of the same months (the summary is
        # still being computed after a restart) are shown without its address
        w = None
    who = t["cr_hidden"] if not w else t.get("cr_" + str(c.get("src")), t["cr_other"])
    facts, rows = [], []
    if h is not None:
        n = h["n"]
        if not n:
            facts.append(t["cr_first" if res.get("in_sample") else "cr_first_out"])
        else:
            facts.append(_counted(t["cr_n1"] if n == 1 else t["cr_n"].format(n=_num(n, lang)), h))
            if h.get("outside"):
                facts.append(t["cr_out"].format(k=_num(h["outside"], lang)))
            if h["old_24h"]:
                m = _num(h["old_24h"], lang)
                base = _cr_base(res, h, m, lang) if h["expected_died_24h"] is not None else ""
                facts.append(t["cr_died"].format(x=_num(h["died_24h"], lang), m=m, base=base))
            if h["rugs_known"]:
                facts.append(t["cr_rugs"].format(z=_num(h["rugs"], lang), k=_num(h["rugs_known"], lang)))
            if h["old_7d"]:
                facts.append(t["cr_alive"].format(w=_num(h["alive_7d"], lang), o=_num(h["old_7d"], lang)))
            a, b = h.get("first_ts"), h.get("last_ts")
            if a and b:
                da, db_ = _day(a, lang), _day(b, lang)
                facts.append(t["cr_span"].format(a=da, b=db_) if da != db_ else
                             t["cr_span1" if n == 1 else "cr_span_day"].format(a=da))
            if w:   # the wallet's other tokens are listed only next to its address (they lead straight to it)
                for it in h["items"]:
                    bits = [t["cr_grad"].format(d=_day(it["created_ts"], lang))] if it.get("created_ts") else []
                    bits.append(t["cr_f_" + it["fate"]])
                    rows.append({"name": it.get("name"), "pool": it.get("pool"), "text": " · ".join(bits)})
    return {"who": who, "wallet": w, "facts": facts, "rows": rows, "note": bool(w)}


def _after(sec, lang):
    t = T[lang]
    if sec < 60:
        return t["fb_s"].format(n=int(sec))
    if sec < 3600:
        return t["fb_min"].format(n=int(sec // 60))
    return t["fb_hr"].format(n=int(sec // 3600))


def first10_lines(res, lang="en"):
    """10.12. (Helius plan): the first-buyer block as text for the page, or None when the result has no such part
    (not a graduation). {"state", "h", "msg"} for "none" / "empty"; for "ok" also "lead", "th", "rows" [{"wallet"
    (the address or None), "after", "n", "x2", "dead"} (counts as text, "–" without a record)], "sum", "src",
    "note". Counts, times and thresholds as past facts only: no label, no advice."""
    from longtail import hkanaliza as HK
    from ui import longtailpub as LT
    f, t = res.get("first10"), T[lang]
    if not isinstance(f, dict) or res.get("state") != "graduated":
        return None
    st = f.get("state")
    if st != "ok" or not f.get("buyers"):
        return {"state": st if st == "empty" else "none", "h": t["fb_h"],
                "msg": t["fb_empty" if st == "empty" else "fb_none"]}
    bs = f["buyers"]
    rows = []
    for b in bs:
        p = b.get("prior")
        rows.append({"wallet": _valid(b.get("wallet")), "after": _after(b.get("after_s") or 0, lang),
                     "n": _num(p["n"], lang) if p else "–", "x2": _num(p["x2"], lang) if p else "–",
                     "dead": _num(p["dead"], lang) if p else "–"})
    m = HK.GOOD_PRIOR_N
    if not f.get("records"):
        summ = t["fb_norec"]
    elif f.get("with_record"):
        summ = t["fb_sum"].format(k=_num(f["with_record"], lang), n=_num(len(bs), lang), m=m,
                                  g=_num(f.get("good") or 0, lang), d=_num(f.get("dead_rec") or 0, lang),
                                  p=LT._pct(HK.DEAD_PRIOR_SHARE, lang))
    else:
        summ = t["fb_sum_none"].format(n=_num(len(bs), lang), m=m)
    lead = t["fb_lead"].format(n=_num(len(bs), lang), k=f.get("first_n")) + _kada(t["fb_uz"], f.get("random"), lang)
    return {"state": "ok", "h": t["fb_h"], "lead": lead,
            "th": t["fb_th"].split("|"), "rows": rows, "sum": summ, "src": t.get(f"fb_src_{f.get('src')}", ""),
            "note": t["fb_note"]}


def rug_line(res, lang="en"):
    """The rug sentence for the page (always "in its first 6 hours"), or None when the result has no rug part."""
    lang = "hr" if lang == "hr" else "en"
    r, t = res.get("rug"), T[lang]
    if res.get("state") != "graduated" or not isinstance(r, dict):
        return None
    if r.get("state") == "rug":
        return t["rug_at"].format(m=_num(r["minute"], lang)) if r.get("minute") is not None else t["rug_yes"]
    if r.get("state") == "young":
        later = r.get("later")
        return t["rug_young"] + (" " + t["rug_later"].format(n=later) if later else "")
    return t["rug_no"] if r.get("state") == "none" else t["rug_unknown"]


def _band(lo, hi, lang):
    """A band of two shares as "1.3-3.0%" (HR "1,3-3,0 %"): the unit once, after the upper end."""
    LT = _fmt()
    a = LT._pct(lo, lang).replace(" %", "").replace("%", "")
    return f"{a}-{LT._pct(hi, lang)}"


def similar_long_lines(res, lang="en"):
    """Text for the page's "similar tokens later" block: {"days": sentence, "note": sentence | None, "rug": sentence |
    None, "where": sentence | None, "table": [(band label, rugs, share text)]}, or None. Every number has its n; a
    point that is not ripe is never a value."""
    lang = "hr" if lang == "hr" else "en"
    g, t, LT = res.get("similar_long"), T[lang], _fmt()
    if res.get("state") != "graduated" or not isinstance(g, dict):
        return None
    lab = (g.get("bucket") or "").replace(">=", "≥ ").replace("<", "< ") + " FDV"
    lp = res.get("launchpad") or ""
    if g["days"]:
        parts = ", ".join(t["sl_part"].format(d=x["d"], p=LT._pct(x["s"], lang), band=_band(x["lo"], x["hi"], lang))
                          for x in g["days"])
        days = t["sl_days"].format(lp=lp, b=lab, parts=parts, n=_num(g["n"], lang))
    else:
        days = t["sl_fill"].format(lp=lp, b=lab)
    out = {"days": days, "note": t["sl_note"] if g["days"] else None, "rug": None, "where": None, "table": []}
    if g.get("rug"):
        out["rug"] = t["sl_rug"].format(p=LT._pct(g["rug"]["share"], lang), n=_num(g["rug"]["n"], lang))
        if (res.get("sample") or {}).get("random"):       # every one is seen, not every one followed
            out["rug"] = out["rug"].replace("seen live", "followed live").replace("viđenih uživo", "praćenih uživo")
    w = g.get("where")
    if w:
        out["where"] = t["sl_where"].format(band=t[f"sl_b{w['top']}"], k=_num(w["bands"][w["top"]], lang),
                                            n=_num(w["n"], lang))
        out["table"] = [(t[f"sl_b{i}"], _num(k, lang), LT._pct(k / w["n"], lang)) for i, k in enumerate(w["bands"])]
    return out


def _creator_reason(res, lang):
    """LT2: the creator's earlier graduations as a reason, only when longtail.lt2 says the record stands out from all
    graduations of the same months (its own rule) and both numbers can be put side by side. No address in it."""
    h = (res.get("creator") or {}).get("hist") if isinstance(res.get("creator"), dict) else None
    if not h or h.get("stands_out") is not True or not h.get("n") or not h.get("old_24h") \
            or h.get("expected_died_24h") is None:
        return None
    m = _num(h["old_24h"], lang)
    return _counted(T[lang]["r_creator"], h).format(n=_num(h["n"], lang), x=_num(h["died_24h"], lang), m=m,
                                                    base=_cr_base(res, h, m, lang))


def reasons(res, lang="en"):
    """At most three reasons, the strongest first: a risky Solana reading, the creator's record when it stands out
    (LT2), cohort, Solana now, first buyers (database only)."""
    lang = "hr" if lang == "hr" else "en"
    t, LT, out = T[lang], _fmt(), []
    st = res.get("state")
    if st in ("invalid", "not_token", "busy") or (st == "unavailable" and not res.get("mint")):
        return []
    cohort = None
    if res.get("cond"):
        parts = t["and"].join(t["cond_part"].format(p=LT._pct(c["share"], lang), to=t[f"d{c['to_h']}"],
                                                    n=_num(c["n"], lang)) for c in res["cond"])
        cohort = t["cond"].format(lp=res["launchpad"], age=_ago(res.get("age_h"), lang), parts=parts,
                                  sample=_sample(res, lang).rstrip("."))   # its own full stop ends the HR date
    elif res.get("similar"):
        g = res["similar"]
        parts = [t["sim24"].format(p=LT._pct(g["s24"], lang))] if g.get("ripe24") else []
        if g.get("ripe168"):
            parts.append(t["sim168"].format(p=LT._pct(g["s168"], lang)))
        lab = (g.get("bucket") or "").replace(">=", "≥ ").replace("<", "< ") + " FDV"
        cohort = t["sim"].format(lp=res["launchpad"], b=lab, parts=", ".join(parts), n=_num(g["n"], lang),
                                 sample=_sample(res, lang))
    sol, risky = _sol_reason(res, lang)
    if risky:
        out.append(sol)
    cr = _creator_reason(res, lang) if st == "graduated" else None
    if cr:
        out.append(cr)
    if cohort:
        out.append(cohort)
    if not risky:
        out.append(sol)
    fb = res.get("first_buyers")
    if fb and res.get("in_sample") and fb.get("share") is not None:
        hi = fb["pct"] >= 0.5
        out.append(t["top5_hi" if hi else "top5_lo"].format(s=LT._pct(fb["share"], lang),
                                                             p=LT._pct(fb["pct"] if hi else 1 - fb["pct"], lang)))
    return out[:3]


# ---------- command line (no key needed) ----------------------------------------------------------------------------

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m longtail.check",
                                 description="Check one token by its mint address (no key needed).")
    ap.add_argument("mint")
    ap.add_argument("--lang", choices=("en", "hr"), default="en")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = check(a.mint)
    network_fail = res["state"] == "unavailable" and not res.get("limited")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(headline(res, a.lang))
        for r in reasons(res, a.lang):
            print(" - " + r)
        c = res["calls"]
        print(f"calls: CoinGecko {c['cg']}, Solana RPC {c['rpc']}" + (", cache used" if c["cached"] else ""))
        print(CREDIT)
    if network_fail:
        # 15.12.: the usual cause on a keyless run is the public API's limit (right after the sample load), not the
        # network, so the line says both and what to do
        print("Could not read live data: the public API asked to slow down, or CoinGecko or the Solana RPC could not "
              "be reached from this machine. Wait a minute and run the same command again.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
