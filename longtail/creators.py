"""Who launched a graduated token, and whether that address is an ordinary wallet (Graduation Survival 2, job
"creator"). Free reads on Solana; no CoinGecko call here.

  curve pass    pump.fun tokens (mint ends in "pump") of graduations without a 'curve' row in `creators`: the token's
                bonding-curve account (pumpcurve.curve_address) holds the creator in bytes 49..81. 100 tokens per
                getMultipleAccounts call, asking only for those 33 bytes (dataSlice offset 48, length 33). The row
                says creator '' when the account has none, and pda = 1 when the address is a program-derived account
                (the creator fee was handed to a program, so it is not a person's wallet).
  wallet check  creators with two or more graduations, and wallets that sold right before two or more rugs
                (seller_stats), without a `wallet_kind` row (or with one older than 7 days): who owns the account.
                100 per getMultipleAccounts call with a zero-length data slice: owner (the program id, '' when there
                is no account) and executable. A wallet whose owner is the System Program is an ordinary
                wallet; anything else is a program or a service account, and the pages do not list it.

The node is LONGTAIL_CHECK_RPC_URL or the public Solana node. Never SOLANA_RPC_URL: that is the real-money RPC.
A token's preferred creator: the 'gt' row when it has an address, else the 'curve' row when it is not a PDA.
"""
import base64
import os
import sqlite3
import time

from longtail import pumpcurve
from longtail.solana import DEFAULT_RPC, Rpc

RPC_ENV = "LONGTAIL_CHECK_RPC_URL"     # the same node as the token check (longtail/check.py)
SYSTEM_PROGRAM = "11111111111111111111111111111111"
KEYS = 100                 # accounts per getMultipleAccounts call (the RPC's limit)
MIN_GAP_S = 0.5            # the public node allows 40 calls of one method per 10 s; this stays well under it
MIN_AGE_S = 600            # a new graduation is read once it is 10 minutes old
KIND_TTL_S = 7 * 86400     # the wallet check is repeated after a week
MIN_GRADS = 2              # only creators with this many graduations get the wallet check
SELL_RUGS = 2              # and wallets that sold in the window before this many rugs (seller_stats.rugs_window)
GRAD = "fdv0 >= 20000 AND fdv0 <= 500000"


def rpc(opener=None):
    """The RPC client for these reads. Its URL is given explicitly, so Rpc never falls back to SOLANA_RPC_URL."""
    return Rpc(url=(os.environ.get(RPC_ENV) or "").strip() or DEFAULT_RPC, opener=opener, min_gap=MIN_GAP_S)


def _accounts(rpc_, keys, offset, length):
    """[account or None] for `keys` (one call), or None when the node did not answer with one entry per key."""
    r = rpc_.call("getMultipleAccounts", [list(keys), {"encoding": "base64",
                                                       "dataSlice": {"offset": offset, "length": length}}])
    vals = (r or {}).get("value") if isinstance(r, dict) else None
    if not isinstance(vals, list) or len(vals) != len(keys):
        return None
    return vals


def _data(acc):
    d = (acc or {}).get("data")
    try:
        return base64.b64decode(d[0]) if isinstance(d, (list, tuple)) and d else b""
    except (ValueError, TypeError):
        return b""


def curve_due(con, now=None, limit=KEYS):
    """pump.fun tokens of graduations at least 10 minutes old without a 'curve' row, newest first."""
    now = time.time() if now is None else now
    return [r[0] for r in con.execute(
        f"SELECT p.token, MAX(p.created_ts) AS c FROM pools p WHERE p.launchpad = 'pump.fun' AND p.token LIKE '%pump' "
        f"AND {GRAD} AND p.created_ts <= ? AND NOT EXISTS (SELECT 1 FROM creators c WHERE c.token = p.token AND "
        "c.src = 'curve') GROUP BY p.token ORDER BY c DESC, p.token LIMIT ?",
        (int(now - MIN_AGE_S), int(limit))).fetchall()]


def curve_pass(con, rpc_, now=None, max_calls=10):
    """Up to max_calls RPC calls of the curve pass. Returns (calls made, more to do, ok). A call the node did not
    answer writes nothing and ends the pass with ok False (the same tokens come up again later)."""
    now = time.time() if now is None else now
    calls = 0
    while calls < max_calls:
        tokens = curve_due(con, now, KEYS)
        if not tokens:
            return calls, False, True
        addr, rows = {}, []
        for t in tokens:
            try:
                addr[t] = pumpcurve.curve_address(t)
            except ValueError:            # not a 32-byte base58 address: nothing to read, and it is not asked again
                rows.append((t, "curve", "", 0, int(now)))
        keys = list(addr)
        if keys:
            calls += 1
            vals = _accounts(rpc_, [addr[t] for t in keys], pumpcurve.SLICE_AT, pumpcurve.SLICE_LEN)
            if vals is None:
                _store(con, rows)
                return calls, True, False
            for t, acc in zip(keys, vals):
                creator, pda = pumpcurve.curve_creator(_data(acc)) if acc else (None, False)
                rows.append((t, "curve", creator or "", int(bool(creator and pda)), int(now)))
        _store(con, rows)
    return calls, bool(curve_due(con, now, 1)), True


def _store(con, rows):
    con.executemany("INSERT OR REPLACE INTO creators (token, src, creator, pda, read_ts) VALUES (?,?,?,?,?)", rows)
    con.commit()


def preferred(con):
    """{token: creator}: the 'gt' creator when it has one, else the 'curve' creator when it is not a PDA."""
    out = {}
    for token, src, creator, pda in con.execute("SELECT token, src, creator, pda FROM creators WHERE creator != '' "
                                                "AND src IN ('gt', 'curve') ORDER BY src"):   # 'curve' before 'gt'
        if src == "gt" or not pda:
            out[token] = creator
    return out


def kind_due(con, now=None):
    """Wallets whose account was not checked in the last 7 days: creators with MIN_GRADS or more graduations, and
    wallets that sold right before SELL_RUGS or more rugs (seller_stats, filled by the night pass of
    longtail/sellers.py)."""
    now = time.time() if now is None else now
    n = {}
    for creator in preferred(con).values():
        n[creator] = n.get(creator, 0) + 1
    want = {w for w, k in n.items() if k >= MIN_GRADS}
    try:
        want |= {r[0] for r in con.execute("SELECT wallet FROM seller_stats WHERE rugs_window >= ?", (SELL_RUGS,))}
    except sqlite3.Error:     # an older database without the table: the creators alone
        pass
    fresh = {r[0] for r in con.execute("SELECT wallet FROM wallet_kind WHERE read_ts > ?", (int(now - KIND_TTL_S),))}
    return sorted(w for w in want if w and w not in fresh)


def _is_address(w):
    try:
        return len(pumpcurve.b58decode(w)) == 32
    except ValueError:
        return False


def kind_pass(con, rpc_, wallets, now=None, max_calls=5):
    """The wallet check for `wallets`: owner ('' when the account does not exist) and executable. Returns (calls
    made, wallets left, ok). Something that is not an address gets the owner 'invalid' without a call (one bad key
    would make the node refuse the whole call)."""
    now = time.time() if now is None else now
    bad = [w for w in wallets if not _is_address(w)]
    if bad:
        _kinds(con, [(w, "invalid", 0, int(now)) for w in bad])
    calls, left = 0, [w for w in wallets if w not in set(bad)]
    while left and calls < max_calls:
        chunk, left = left[:KEYS], left[KEYS:]
        calls += 1
        vals = _accounts(rpc_, chunk, 0, 0)
        if vals is None:
            return calls, len(chunk) + len(left), False
        _kinds(con, [(w, (acc or {}).get("owner") or "", int(bool((acc or {}).get("executable"))), int(now))
                     for w, acc in zip(chunk, vals)])
    return calls, len(left), True


def _kinds(con, rows):
    con.executemany("INSERT OR REPLACE INTO wallet_kind (wallet, owner, executable, read_ts) VALUES (?,?,?,?)", rows)
    con.commit()


def step(con, rpc_, now=None, max_calls=10):
    """One turn of the job: the curve pass, then (when it has nothing left) the wallet check. Returns {"rpc": calls
    made, "more": something is still due, "ok": False when the node did not answer (the caller waits before the next
    turn)}."""
    now = time.time() if now is None else now
    calls, more, ok = curve_pass(con, rpc_, now, max_calls)
    if more or not ok or calls >= max_calls:
        return {"rpc": calls, "more": more or calls >= max_calls, "ok": ok}
    k, left, ok = kind_pass(con, rpc_, kind_due(con, now), now, max_calls - calls)
    return {"rpc": calls + k, "more": bool(left), "ok": ok}


def pending(con, now=None):
    """Tokens still without a 'curve' row (a count for the owner's checks)."""
    now = time.time() if now is None else now
    return con.execute(
        f"SELECT COUNT(DISTINCT p.token) FROM pools p WHERE p.launchpad = 'pump.fun' AND p.token LIKE '%pump' AND "
        f"{GRAD} AND p.created_ts <= ? AND NOT EXISTS (SELECT 1 FROM creators c WHERE c.token = p.token AND "
        "c.src = 'curve')", (int(now - MIN_AGE_S),)).fetchone()[0]
