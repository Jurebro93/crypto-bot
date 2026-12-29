"""Who launched a graduated token, and whether that address is an ordinary wallet (Graduation Survival 2, job
"creator"). The curve pass and the wallet check are free reads on Solana; the GT pass asks CoinGecko (counted under
"creator" inside the lt2 slot).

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
  GT pass       every graduation token without a 'gt' row: CoinGecko's token info (/networks/solana/tokens/{mint}/info,
                1 call a token) gives `developer_address`. Order: pump.fun tokens whose curve creator is a PDA or
                missing first (the curve gave no person), then letsbonk, then bags, then the rest; newest first
                inside each group. The row says creator '' when the field is null or CoinGecko has no such token, and
                pda = 1 when the address is a program-derived account. Pretpostavka (8.12.): the paid answer carries
                the field (the public one did on 9.12.). The first answer that lacks the key entirely stops the
                pass for good: kv creator:gt_stopped is set, one line is logged, nothing is written for that token,
                and the curve pass still gives the pump.fun creators. New 'gt' creators with two or more graduations
                get the wallet check on the next RPC pass.

The node is LONGTAIL_CHECK_RPC_URL or the public Solana node. Never SOLANA_RPC_URL: that is the real-money RPC.
A token's preferred creator: the 'gt' row when it has an address, else the 'curve' row when it is not a PDA.
"""
import base64
import os
import sqlite3
import time
import urllib.error

from longtail import pumpcurve, store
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
GT_GRAD = "p.fdv0 >= 20000 AND p.fdv0 <= 500000 AND p.launchpad IS NOT NULL AND p.launchpad != ''"   # = deep.GRAD
GT_STOP_KEY = "creator:gt_stopped"   # set (to the time and the token) when an answer lacked developer_address
GT_TRIES = 3               # a token whose read failed this many times gets creator '' and is left alone
GT_WAIT_S = 3600           # a token whose read failed waits this long; the tokens after it are read meanwhile
GT_BACKLOG_S = 3600        # gt_pending counts tokens older than this (the newest hour is the daily trickle)
_GT_FAILS = {}             # token -> [failed reads in this process, not before this time]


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
    """pump.fun tokens of graduations at least 10 minutes old without a 'curve' row, newest first; also the graduations
    outside the tracker's random sample (own_new 'izvan', longtail/vlastiti.py), so that a wallet's launches are counted
    in full: the read is free."""
    now = time.time() if now is None else now
    todo = ("p.token LIKE '%pump' AND p.created_ts <= ? AND NOT EXISTS (SELECT 1 FROM creators c WHERE c.token = p.token "
            "AND c.src = 'curve') GROUP BY p.token ORDER BY c DESC, p.token LIMIT ?")
    out = []
    for src in (f"pools p WHERE p.launchpad = 'pump.fun' AND {GRAD} AND ", "own_new p WHERE p.state = 'izvan' AND "):
        try:
            out += [r[0] for r in con.execute("SELECT p.token, MAX(p.created_ts) AS c FROM " + src + todo,
                                              (int(now - MIN_AGE_S), int(limit) - len(out))).fetchall()]
        except sqlite3.OperationalError as e:
            if "own_new" not in str(e):      # no such table: the tracker has not run on the own key here
                raise
    return out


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


def gt_stopped(con):
    """True once an answer lacked developer_address (kv creator:gt_stopped; the value "0" or nothing: running)."""
    v = store.kv_get(con, GT_STOP_KEY)
    return bool(v) and v != "0"


_GT_DUE = (f"FROM pools p WHERE {GT_GRAD} AND p.created_ts <= ? AND NOT EXISTS (SELECT 1 FROM creators c WHERE "
           "c.token = p.token AND c.src = 'gt')")


def gt_due(con, now=None, limit=40, no_person=False):
    """Graduation tokens at least 10 minutes old without a 'gt' row, in the order of the GT pass: pump.fun tokens
    whose curve gave no person (the curve creator is a PDA or '', or the mint has no pump.fun suffix, so it has no
    curve to read), then letsbonk, then bags, then the rest; newest first inside each group. A token whose last read
    failed less than GT_WAIT_S ago is left out. no_person: only the first group, whose curve was read and gave no
    person (the own key's small budget, longtail/vlastiti.py)."""
    now = time.time() if now is None else now
    only = ("AND EXISTS (SELECT 1 FROM creators v WHERE v.token = p.token AND v.src = 'curve' AND (v.pda = 1 OR "
            "v.creator = '')) " if no_person else "")
    wait = {t for t, (_n, until) in _GT_FAILS.items() if until > now}
    rows = con.execute(
        "SELECT p.token, MAX(p.created_ts) AS c, MIN(CASE WHEN p.launchpad = 'pump.fun' AND (p.token NOT LIKE '%pump' "
        "OR EXISTS (SELECT 1 FROM creators v WHERE v.token = p.token AND v.src = 'curve' AND (v.pda = 1 OR "
        "v.creator = ''))) THEN 0 WHEN p.launchpad = 'letsbonk' THEN 1 WHEN p.launchpad = 'bags' THEN 2 ELSE 3 END) "
        f"AS g {_GT_DUE} {only}GROUP BY p.token ORDER BY g, c DESC, p.token LIMIT ?",
        (int(now - MIN_AGE_S), int(limit) + len(wait))).fetchall()
    return [r[0] for r in rows if r[0] not in wait][:int(limit)]


def gt_pending(con, now=None):
    """Tokens older than an hour still without a 'gt' row (for the backfill flag); 0 once the pass is stopped."""
    if gt_stopped(con):
        return 0
    now = time.time() if now is None else now
    return con.execute(f"SELECT COUNT(DISTINCT p.token) {_GT_DUE}",
                       (int(now - max(MIN_AGE_S, GT_BACKLOG_S)),)).fetchone()[0]


def _gt_row(token, attrs, now):
    addr = (attrs or {}).get("developer_address")
    addr = addr.strip() if isinstance(addr, str) else ""
    if not addr or not _is_address(addr):
        return (token, "gt", "", 0, int(now))
    return (token, "gt", addr, int(not pumpcurve.on_curve(pumpcurve.b58decode(addr))), int(now))


def _gt_failed(token, now):
    """Note a failed read of `token`: it waits GT_WAIT_S while the tokens after it are read. True once it has failed
    GT_TRIES times (it then gets creator '' and is not asked again)."""
    n = _GT_FAILS.get(token, [0, 0])[0] + 1
    if n >= GT_TRIES:
        _GT_FAILS.pop(token, None)
        return True
    _GT_FAILS[token] = [n, now + GT_WAIT_S]
    return False


def gt_step(con, gk, now=None, max_calls=40, log=print, no_person=False):
    """Up to max_calls CoinGecko calls of the GT pass (1 a token; a retry after 429 or a server error counts too, as
    in the other lt2 steps). Returns {"calls": made, "more": tokens still due, "stopped": the pass is stopped}.
    Answers already read are kept when a later call fails. A 400 / 422 (CoinGecko does not take that address) gives
    creator ''. A 401 / 403 (the key, not the token) is raised as it is. Any other failure is raised (the loop logs it
    and the job waits) and that token waits GT_WAIT_S while the tokens after it are read; after GT_TRIES failures it
    gets creator '', so no token is asked forever and one bad token never holds up the rest. The step is only called
    with an allowance (Lt2.turn, lt2_once), so a refused call is not expected here."""
    if gt_stopped(con):
        return {"calls": 0, "more": False, "stopped": True}
    now = time.time() if now is None else now
    start, rows = gk.calls, []

    def used():
        return gk.calls - start
    try:
        while used() < max_calls:
            tokens = gt_due(con, now, max_calls - used(), no_person)
            if not tokens:
                break
            for t in tokens:
                if used() >= max_calls:
                    break
                try:
                    a = gk.token_info(t)
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403) or (e.code not in (400, 422) and not _gt_failed(t, now)):
                        raise
                    a = None
                except Exception:  # noqa: BLE001  unreachable, timed out, not JSON: this token waits, the rest go on
                    if not _gt_failed(t, now):
                        raise
                    a = None
                _GT_FAILS.pop(t, None)
                if a is not None and "developer_address" not in a:
                    store.kv_set(con, GT_STOP_KEY, f"{int(now)} {t}")
                    con.commit()
                    log(f"lt2 creator: CoinGecko's token info has no developer_address field (token {t}); the GT "
                        "pass is stopped (kv creator:gt_stopped), the curve pass goes on")
                    return {"calls": used(), "more": False, "stopped": True}
                rows.append(_gt_row(t, a, now))
            _store(con, rows)
            rows = []
    finally:
        if rows:
            _store(con, rows)
    return {"calls": used(), "more": bool(gt_due(con, now, 1, no_person)), "stopped": False}


def pending(con, now=None):
    """Tokens still without a 'curve' row (a count for the owner's checks)."""
    now = time.time() if now is None else now
    return con.execute(
        f"SELECT COUNT(DISTINCT p.token) FROM pools p WHERE p.launchpad = 'pump.fun' AND p.token LIKE '%pump' AND "
        f"{GRAD} AND p.created_ts <= ? AND NOT EXISTS (SELECT 1 FROM creators c WHERE c.token = p.token AND "
        "c.src = 'curve')", (int(now - MIN_AGE_S),)).fetchone()[0]
