"""Graduation Survival 2: one fate per graduation, by one rule, and the facts joined to it.

Everything a page says about a graduation comes from here, so no page recomputes the rule:

  * the hourly fate of the first week (longtail/analyze: hourly_points + fate; live pools from their readings),
  * R2, after the first week: one point per complete UTC day from the day candles, to 90 days. Dead when the day's
    close is at or under 10 % of the graduation price or the day's volume is under $500; a day without a candle is a
    day without a trade. Day candles count only when the day series reaches back to the last hourly candle; a read
    that came back empty or short is a gap in the source, and the graduation is then only known to the end of its
    hourly path,
  * R3, the cause: a rug (the crash read of its first 6 hours) or a slow death,
  * entry: the age at which we first saw the graduation. Survival counts a graduation only from that age
    (analyze.km(..., entry=)); one that was found weeks later says nothing about the weeks before,
  * the creator wallet and how many earlier graduations of the sample the same wallet launched.

Reads only: every function takes the caller's connection and never writes to the database. A table that does not
exist yet (the collection of day candles, crash reads, creators, sellers and the on-chain sample fills them) reads as
empty, and the rows are then exactly the rows of 8 Dec 2026. Standard library and SQLite only.
"""
import bisect
import os
import sqlite3
import time

from longtail import analyze as A

H = 3600
DAY = 86400
# Internal rules of the analysis. They are never shown to a user: pages print results with their n and dates.
CPS2 = (1, 6, 24, 72, 168, 720, 1440, 2160)
LONG_CPS = (720, 1440, 2160)
LONG_H = 2160             # the fate is followed to 90 days
LIFE_DONE = 0.95
REPEAT_MIN = 3
SELL_RUGS_MIN = 3
SELL_LIFT = 3.0
TOP_N = 20
RUG_MIN_AGE_H = 170
COMPLETE_ENTRY_H = 1
HIST_MAX = 500            # creator_history reads at most this many of a wallet's graduations (the newest)
STAND_Z = 1.64
STAND_MIN = 1.5
SYSTEM_PROGRAM = "11111111111111111111111111111111"
NOT_SHOWN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "not_shown.txt")
CREATOR_SRC = ("gt", "curve", "launchlab", "dbc")   # the order in which a token's creator rows are preferred
LIFE_OK = ("ok", "empty", "partial")                 # a day-candle read that is finished (an 'error' is retried)
_LP = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
EXTRA_KEYS = ("entry_h", "chain", "ours", "rug", "cause", "crash_min", "pre_fdv", "peak_fdv", "long", "known_h",
              "creator", "creator_src", "prior", "fin", "alive_h", "life")


# ---------- reading ---------------------------------------------------------------------------------------------------

def _rows(con, sql, args=()):
    """The rows of a query as tuples; a table that does not exist (or any other SQLite error) reads as no rows."""
    try:
        return [tuple(r) for r in con.execute(sql, args)]
    except sqlite3.Error:
        return []


def _dicts(con, sql, args=()):
    try:
        cur = con.execute(sql, args)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur]
    except sqlite3.Error:
        return []


def _groups(con, sql):
    """(key, [rows as tuples]) from one query ordered by its first column; a missing table yields nothing."""
    try:
        cur = con.execute(sql)
    except sqlite3.Error:
        return
    key, rows = None, []
    for r in cur:
        if r[0] != key:
            if key is not None:
                yield key, rows
            key, rows = r[0], []
        rows.append(tuple(r))
    if key is not None:
        yield key, rows


def _candle_groups(con):
    """(pool, finalized, [(ts, o, c, v)]) for every pool with a candles row, in one ordered pass. finalized = the
    marker row ts = -1 (the pool's week was read)."""
    try:
        cur = con.execute("SELECT pool, ts, o, c, v FROM candles ORDER BY pool, ts")
    except sqlite3.Error:
        return
    pool, fin, rows = None, False, []
    for p, ts, o, c, v in cur:
        if p != pool:
            if pool is not None:
                yield pool, fin, rows
            pool, fin, rows = p, False, []
        if ts > 0:
            rows.append((ts, o, c, v))
        elif ts == -1:
            fin = True
    if pool is not None:
        yield pool, fin, rows


def _launchpad(row):
    lp = row.get("launchpad")
    if lp:
        return lp
    for name, (dex, suffix) in _LP.items():
        if row.get("dex") == dex and (row.get("token") or "").endswith(suffix):
            return name
    return None


# ---------- one pool's fate ------------------------------------------------------------------------------------------

def _hourly_state(row, c, fin, sz):
    """The small state of a pool with hourly candles `c`, or None when it is not a graduation of the sample."""
    created = row["created_ts"]
    p0 = row["price0"] or c[0][1]
    f0 = row["fdv0"] or (p0 or 0) * 1e9
    if not (p0 and A.is_grad(f0)):
        return None
    pts = A.hourly_points(c, created, p0, fin, sz)
    ev, last, peak = A.fate(p0, pts)
    return {"p0": p0, "f0": f0, "ev": ev, "last": last, "peak_h": peak, "peak": peak, "last_c": c[-1][2],
            "last_c_ts": c[-1][0], "end_ts": int(round(created + pts[-1][0] * H)), "fin": fin, "alive_h": ev is None,
            "long": False}


def _obs_state(row, o):
    """The same for a pool without candles: its live readings `o` = [(pool, ts, age_h, price, vol_h24, fdv)]."""
    p0 = row["price0"]
    f0 = row["fdv0"] or (p0 or 0) * 1e9
    pts = [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in o if x[2] is not None]
    if not (p0 and pts and A.is_grad(f0)):
        return None
    ev, last, peak = A.fate(p0, pts)
    return {"p0": p0, "f0": f0, "ev": ev, "last": last, "peak_h": peak, "peak": peak, "last_c": None,
            "last_c_ts": None, "end_ts": None, "fin": False, "alive_h": False, "long": False}


def _extend(s, created, days, life):
    """R2: carry a pool that is alive at the end of its hourly path through its day candles.

    days = [(pool, ts, c, v)] of the pool; life = (read_ts, status) of its day-candle read. Nothing happens (the pool
    stays known only to its hourly end) unless the read is 'ok' and the day series starts on or before the UTC day of
    the last hourly candle: a pool that traded that day must have that day's candle, so a series that starts later
    is a gap in the source and its missing days are not days without a trade."""
    if not s or s["ev"] is not None or s["last_c_ts"] is None or not life or life[1] != "ok" or not life[0] or not days:
        return
    by = {}
    for x in days:
        if x[1] and x[1] > 0:
            by[x[1] - x[1] % DAY] = (x[2], x[3])
    if not by or min(by) > s["last_c_ts"] - s["last_c_ts"] % DAY:
        return
    d = -(-(s["end_ts"]) // DAY) * DAY          # the first UTC midnight at or after the end of the hourly path
    carry, p0, read_ts = s["last_c"], s["p0"], life[0]
    while d + DAY <= read_ts and s["last"] < LONG_H:
        age = (d + DAY - created) / H
        cv = by.get(d)
        price = cv[0] if cv and cv[0] is not None else carry
        vol = (cv[1] or 0) if cv else 0
        if price is not None and price > 0:
            s["peak"] = max(s["peak"], price / p0)
        s["long"] = True
        s["last"] = age
        if (price is not None and price <= A.DEAD_PRICE * p0) or vol < A.DEAD_VOL_USD:
            s["ev"] = age
            return
        carry = price
        d += DAY


def _pick_creator(rows):
    """(creator, src) of one token from its creators rows [(src, creator, pda)]: the first non-empty address that is
    not a program-derived address, CoinGecko's "launched by" before the launchpad's own account; else (None, None)."""
    by = {r[0]: r for r in rows}
    for src in CREATOR_SRC:
        r = by.get(src)
        if r and r[1] and not r[2]:
            return r[1], src
    return None, None


def _row(row, s, last_obs, crash, creator, chain, life):
    """The public row of one graduation from its pools row, its state and the joined facts."""
    created = row["created_ts"]
    fnow, fts = last_obs or (None, None)
    if s["last_c_ts"] and (not fts or s["last_c_ts"] + H > fts):
        fnow, fts = (s["last_c"] or 0) * 1e9, s["last_c_ts"] + H
    seen = row.get("first_seen_ts")
    entry = max(0.0, (seen - created) / H) if seen and created else 0.0
    rug = None
    if crash is not None and (crash[0] or 0) > 0:      # a crash read with minute candles; n_min = 0 = nothing to read
        rug = bool(crash[1])
    dead = s["ev"] is not None
    who, src = creator or (None, None)
    return {"pool": row["pool"], "launchpad": _launchpad(row), "name": row["name"], "token": row["token"],
            "created_ts": created, "event": s["ev"], "last": s["last"], "peak_x": round(s["peak_h"], 2),
            "fdv0": row["fdv0"], "fdv_now": fnow, "last_ts": fts,
            "entry_h": 0.0 if chain is not None else entry, "chain": chain is not None,
            "ours": not (chain is not None and not chain),
            "rug": rug, "cause": "rug" if rug else ("slow" if dead and rug is False else None),
            "crash_min": crash[2] if rug else None,
            "pre_fdv": crash[3] * s["f0"] if rug and crash[3] is not None else None,
            "peak_fdv": s["peak"] * s["f0"], "long": s["long"],
            "known_h": s["ev"] if dead else s["last"], "creator": who, "creator_src": src, "prior": None,
            "fin": s["fin"], "alive_h": s["alive_h"], "life": life[1] if life else None}


def fates(con, silent_zero=None, now=None):
    """One row per graduation of the sample, by the one rule.

    The keys of 8 Dec (pool, launchpad, name, token, created_ts, event, last, peak_x, fdv0, fdv_now, last_ts) keep
    their meaning; `event` and `last` now reach past the first week where day candles exist. New keys:
      entry_h      the age in hours at which we first saw the graduation (0 for the pools of a complete on-chain day)
      chain, ours  listed in the complete on-chain sample; ours = False only for a pool that sample found and we had not
      rug          True / False from the crash read of the first 6 hours, None when there is no such read
      cause        'rug', 'slow' (dead and the crash read found no rug) or None (alive, or dead without a crash read)
      crash_min    the minute of the crash (rugs only); pre_fdv = FDV just before it
      peak_fdv     the highest FDV at an hourly or daily close up to the death (or to date)
      long         it has day points; known_h = the age to which its fate is known (the death, else the last point)
      creator, creator_src   the creator wallet and where it was read ('gt', 'curve' ...); None when unknown or a
                   program-derived address
      prior        earlier graduations of the sample from the same creator (created strictly before); None if unknown
      fin, alive_h, life     week read (marker), alive at the end of the hourly path, status of the day-candle read
    Each pool's fate is computed while its rows stream past; only this small row is kept, never a path. silent_zero:
    None = analyze.SILENT_ZERO. `now` is accepted for the callers' convenience; no fate depends on it."""
    sz = A.SILENT_ZERO if silent_zero is None else bool(silent_zero)
    pools = {r["pool"]: r for r in _dicts(con, "SELECT * FROM pools")}
    if not pools:
        return []
    st = {}
    for pool, fin, c in _candle_groups(con):
        row = pools.get(pool)
        if row is None or not row["created_ts"] or not c:
            continue
        st[pool] = _hourly_state(row, c, fin, sz)
    last_obs = {}
    for pool, o in _groups(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs ORDER BY pool, ts"):
        row = pools.get(pool)
        if row is None:
            continue
        last_obs[pool] = (o[-1][5], o[-1][1])
        if pool not in st:
            st[pool] = _obs_state(row, o)
    life = {r[0]: (r[1], r[2]) for r in _rows(con, "SELECT pool, read_ts, status FROM life")}
    if life:
        for pool, d in _groups(con, "SELECT pool, ts, c, v FROM daily ORDER BY pool, ts"):
            s = st.get(pool)
            if s:
                _extend(s, pools[pool]["created_ts"], d, life.get(pool))
    crash = {r[0]: r[1:] for r in _rows(con, "SELECT pool, n_min, crash, crash_min, pre_x FROM crash")}
    by_tok = {}
    for tok, src, who, pda in _rows(con, "SELECT token, src, creator, pda FROM creators"):
        by_tok.setdefault(tok, []).append((src, who, pda))
    chain = {r[0]: r[1] for r in _rows(con, "SELECT pool, ours FROM chain_cohort")}
    out = []
    for pool, s in st.items():
        if s is None:
            continue
        row = pools[pool]
        cr = by_tok.get(row["token"])
        out.append(_row(row, s, last_obs.get(pool), crash.get(pool), _pick_creator(cr) if cr else None,
                        chain.get(pool), life.get(pool)))
    out = A.first_per_token(out)   # one graduation per token (its earliest pool)
    _set_prior(out)
    return out


def _set_prior(rows):
    by = {}
    for r in rows:
        if r["creator"]:
            by.setdefault(r["creator"], []).append(r)
    for items in by.values():
        ts = sorted(x["created_ts"] or 0 for x in items)
        for x in items:
            x["prior"] = bisect.bisect_left(ts, x["created_ts"] or 0)


# ---------- one pool, with per-pool queries (the token check) ----------------------------------------------------------

def _pool_row(con, pool):
    r = _dicts(con, "SELECT * FROM pools WHERE pool=?", (pool,))
    return r[0] if r else None


def _light(con, row):
    """(in the sample, order) of one pool without reading its path: the same test fates() applies (a price at
    graduation, at least one point, a graduation-sized FDV). order = its place among pools of one token created in
    the same second (pools with candles first, then by address), as fates() meets them."""
    c1 = _rows(con, "SELECT o FROM candles WHERE pool=? AND ts>0 ORDER BY ts LIMIT 1", (row["pool"],))
    if c1 and row["created_ts"]:
        p0 = row["price0"] or c1[0][0]
        return bool(p0 and A.is_grad(row["fdv0"] or (p0 or 0) * 1e9)), (0, row["pool"])
    p0 = row["price0"]
    has = _rows(con, "SELECT 1 FROM obs WHERE pool=? AND age_h IS NOT NULL LIMIT 1", (row["pool"],))
    return bool(p0 and has and A.is_grad(row["fdv0"] or (p0 or 0) * 1e9)), (1, row["pool"])


def _token_pool(con, token):
    """The pools row that stands for a token in the sample (its earliest graduation-sized pool), or None."""
    best = None
    for r in _dicts(con, "SELECT * FROM pools WHERE token=?", (token,)):
        ok, order = _light(con, r)
        if not ok:
            continue
        key = (r["created_ts"] or 0, order)
        if best is None or key < best[0]:
            best = (key, r)
    return best[1] if best else None


def _creator_of(con, token):
    cr = _rows(con, "SELECT src, creator, pda FROM creators WHERE token=?", (token,))
    return _pick_creator(cr) if cr else (None, None)


def _creator_pools(con, creator):
    """The pools rows of the sample's graduations whose creator is this wallet, oldest first."""
    out = []
    for (tok,) in _rows(con, "SELECT DISTINCT token FROM creators WHERE creator=?", (creator,)):
        if not tok or _creator_of(con, tok)[0] != creator:
            continue
        r = _token_pool(con, tok)
        if r is not None:
            out.append(r)
    out.sort(key=lambda r: (r["created_ts"] or 0, r["pool"]))
    return out


def _one(con, row, sz):
    """The fates() row of one pools row (prior not set), or None when the pool is not a graduation of the sample."""
    pool = row["pool"]
    c, fin = [], False
    for ts, o, cl, v in _rows(con, "SELECT ts, o, c, v FROM candles WHERE pool=? ORDER BY ts", (pool,)):
        if ts > 0:
            c.append((ts, o, cl, v))
        elif ts == -1:
            fin = True
    o = _rows(con, "SELECT pool, ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts", (pool,))
    if c and row["created_ts"]:
        s = _hourly_state(row, c, fin, sz)
    else:
        s = _obs_state(row, o) if o else None
    if s is None:
        return None
    lf = _rows(con, "SELECT read_ts, status FROM life WHERE pool=?", (pool,))
    lf = lf[0] if lf else None
    if lf:
        _extend(s, row["created_ts"], _rows(con, "SELECT pool, ts, c, v FROM daily WHERE pool=? ORDER BY ts", (pool,)),
                lf)
    cr = _rows(con, "SELECT n_min, crash, crash_min, pre_x FROM crash WHERE pool=?", (pool,))
    ch = _rows(con, "SELECT ours FROM chain_cohort WHERE pool=?", (pool,))
    who = _creator_of(con, row["token"]) if row["token"] else None
    return _row(row, s, (o[-1][5], o[-1][1]) if o else None, cr[0] if cr else None, who, ch[0][0] if ch else None, lf)


def fate_one(con, pool, silent_zero=None):
    """The row fates() gives for this pool, read with per-pool queries (the token check runs it on a request). None
    when the pool is unknown or is not the graduation of its token in the sample."""
    sz = A.SILENT_ZERO if silent_zero is None else bool(silent_zero)
    row = _pool_row(con, pool)
    if row is None:
        return None
    out = _one(con, row, sz)
    if out is None:
        return None
    if row["token"]:
        best = _token_pool(con, row["token"])
        if best is None or best["pool"] != pool:
            return None
    if out["creator"]:
        mine = row["created_ts"] or 0
        out["prior"] = sum(1 for r in _creator_pools(con, out["creator"]) if (r["created_ts"] or 0) < mine)
    return out


# ---------- a creator's earlier graduations ------------------------------------------------------------------------

def _month(ts):
    return time.strftime("%Y-%m", time.gmtime(ts))


def month_rates(d_lt2):
    """{'YYYY-MM': share of that month's graduations that died within a day}, as found, from the data block's months
    (only months whose 24-hour value is shown). The base rate a creator's record is compared with."""
    out = {}
    for m in (d_lt2 or {}).get("months") or []:
        try:
            s = m["cp"]["24"]
            if m["ripe"]["24"] and s is not None:
                out[m["key"]] = round(1 - s, 4)
        except (KeyError, TypeError):
            continue
    return out


def _fate_word(r, now):
    if r["rug"]:
        return "rug"
    if r["event"] is not None:
        return "slow"
    return "alive" if now - (r["created_ts"] or 0) >= 168 * H else "young"


def _history(rows, now, limit=5, rates=None):
    """The counts of creator_history() from fates rows (any order)."""
    rows = sorted(rows, key=lambda r: (-(r["created_ts"] or 0), r["pool"]))
    died = old24 = alive7 = old7 = rugs = known = 0
    exp, var, exp_ok = 0.0, 0.0, rates is not None
    for r in rows:
        age = (now - (r["created_ts"] or 0)) / H
        ev, kn = r["event"], r["known_h"]
        if age >= 24 and ((ev is not None and ev <= 24) or (kn is not None and kn >= 24)):
            old24 += 1
            died += 1 if ev is not None and ev <= 24 else 0
            p = (rates or {}).get(_month(r["created_ts"] or 0))
            if p is None:
                exp_ok = False
            else:
                exp += p
                var += p * (1 - p)
        if age >= 168 and ((ev is not None and ev <= 168) or (kn is not None and kn >= 168)):
            old7 += 1
            alive7 += 0 if ev is not None and ev <= 168 else 1
        if r["rug"] is not None:
            known += 1
            rugs += 1 if r["rug"] else 0
    expected = round(exp, 2) if exp_ok and old24 else None
    stands = bool(expected is not None and old24 >= REPEAT_MIN and died - exp >= STAND_MIN
                  and died - exp >= STAND_Z * (var ** 0.5))
    ts = [r["created_ts"] for r in rows if r["created_ts"]]
    return {"n": len(rows), "died_24h": died, "old_24h": old24, "expected_died_24h": expected, "stands_out": stands,
            "rugs": rugs, "rugs_known": known, "alive_7d": alive7, "old_7d": old7,
            "first_ts": min(ts) if ts else None, "last_ts": max(ts) if ts else None,
            "items": [{"pool": r["pool"], "name": r["name"], "created_ts": r["created_ts"],
                       "fate": _fate_word(r, now)} for r in rows[:max(0, limit)]]}


def creator_history(con, creator, before_ts=None, limit=5, exclude_pool=None, month_rates=None, now=None):
    """The graduations of the sample launched by one creator wallet, as counts and the newest `limit` rows.

    Only graduations created strictly before `before_ts` (None = all) and never `exclude_pool`: for a token being
    checked this is what the wallet had launched before it, nothing later. Counts:
      n                  graduations we tracked from this wallet
      old_24h, died_24h  of them, at least a day old with a known first day, and how many died within that day
      expected_died_24h  how many of those would have died within a day at the rate of all graduations of the same
                         months (month_rates(...)); None without the rates
      stands_out         the record is clearly worse than that base rate (the rule is internal)
      rugs, rugs_known   rugs in the first 6 hours, among those with a crash read
      alive_7d, old_7d   alive after 7 days, among those at least 7 days old with a known first week
      items[].fate       'rug', 'slow' (dead, no rug measured), 'alive', 'young' (alive, younger than 7 days)
    A wallet with more than HIST_MAX graduations is read for its newest HIST_MAX only (`n` stays the full count)."""
    now = time.time() if now is None else now
    empty = _history([], now)
    if not creator:
        return empty
    rows = [r for r in _creator_pools(con, creator)
            if r["pool"] != exclude_pool and (before_ts is None or (r["created_ts"] or 0) < before_ts)]
    n = len(rows)
    sz = A.SILENT_ZERO
    got = [x for x in (_one(con, r, sz) for r in rows[-HIST_MAX:]) if x is not None]
    out = _history(got, now, limit, month_rates)
    if n > len(got):
        out["n"] = n
        out["stands_out"] = False
        ts = [r["created_ts"] for r in rows if r["created_ts"]]
        out["first_ts"] = min(ts) if ts else out["first_ts"]
    return out


# ---------- which wallets may be listed ------------------------------------------------------------------------------

def show_wallets():
    """The owner's switch for wallet addresses on the pages and in the public data: on unless it is set to "0"."""
    return os.environ.get("LONGTAIL_SHOW_WALLETS", "1") != "0"


def not_shown():
    """The addresses that are never listed (service, router, exchange and market-maker wallets): one per line in
    longtail/not_shown.txt, `#` starts a comment. A missing file is an empty list."""
    out = set()
    try:
        with open(NOT_SHOWN_FILE, encoding="utf-8") as f:
            for line in f:
                w = line.split("#", 1)[0].strip()
                if w:
                    out.add(w)
    except OSError:
        pass
    return out


def _on_curve(wallet):
    """True when the address is an ordinary key (a point on the ed25519 curve), False for a program-derived address
    or anything that is not a 32-byte base58 address."""
    try:
        from longtail import pumpcurve
        raw = pumpcurve.b58decode(wallet)
        return len(raw) == 32 and pumpcurve.on_curve(raw)
    except Exception:  # noqa: BLE001  not an address: not listable
        return False


def _listable(wallet, kind, hidden):
    """kind = (owner, executable) of the wallet's account as read on-chain, or None when it was never read."""
    if not wallet or wallet in hidden or kind is None or not _on_curve(wallet):
        return False
    owner, executable = kind
    if executable:
        return False
    return owner == SYSTEM_PROGRAM or not owner   # an ordinary wallet, or an emptied one (its account is gone)


def listable(con, wallet):
    """May this wallet's address be listed? Only an ordinary wallet: not in not_shown.txt, not a program-derived
    address, and its account as read on-chain is owned by the System Program and not executable, or no longer exists
    (an emptied wallet). A wallet whose account was never read is not listable."""
    k = _rows(con, "SELECT owner, executable FROM wallet_kind WHERE wallet=?", (wallet,))
    return _listable(wallet, (k[0][0] or "", k[0][1]) if k else None, not_shown())


# ---------- groups: survival per checkpoint with its counts --------------------------------------------------------

def _complete(r):
    """Seen from the start: found within the first hour, or a pool of a complete on-chain day."""
    return r["entry_h"] < COMPLETE_ENTRY_H or r["chain"]


def _age_h(r, now):
    return (now - (r["created_ts"] or 0)) / H


def _life_cov(rows, now, cp, entry=True):
    """(due, done) day-candle reads for a checkpoint after the first week: due = pools whose week was read, alive at
    its end, seen before the checkpoint and at least a day past it; done = the read is finished."""
    due = done = 0
    for r in rows:
        if r["fin"] and r["alive_h"] and (not entry or r["entry_h"] < cp) and _age_h(r, now) >= cp + 24:
            due += 1
            done += 1 if r["life"] in LIFE_OK else 0
    return due, done


def _table(rows, now, cps=CPS2, entry=True):
    """Kaplan-Meier of a group at each checkpoint with the counts that decide whether a value is shown.

    entry=True: delayed entry (each row counts from the age at which we saw it); entry=False: every row from age 0,
    "as found". Per checkpoint: s (None when not shown), lo, hi (95 % band), n_risk, min_risk, old (rows seen before
    the checkpoint that are at least that old), known (of those that entered, the ones whose state at the checkpoint
    is settled), ripe. Internal rule for ripe: to 7 days, enough rows are old enough; after 7 days also enough rows
    with a settled state, no thin risk set since the previous checkpoint, nearly all due day-candle reads finished,
    and every earlier checkpoint from 7 days on shown as well."""
    items = [(r["event"], r["last"]) for r in rows]
    ent = [r["entry_h"] for r in rows] if entry else None
    res, curve = A.km(items, cps, entry=ent)
    steps = A.km_steps(items, ent)
    band = A.km_band(steps, cps)
    out, chain_ok, cov = {}, True, {}
    for cp in cps:
        old = known = 0
        for r in rows:
            en = r["entry_h"] if entry else 0.0
            if en >= cp:
                continue
            if _age_h(r, now) >= cp:
                old += 1
            ev, kn = r["event"], r["known_h"]
            if kn is not None and kn > en and ((ev is not None and ev <= cp) or kn >= cp):
                known += 1
        n_risk = res[cp]["at_risk"]
        min_risk = res[cp].get("min_risk", n_risk)
        ripe = old >= A.MIN_GROUP
        if cp > 168:
            due, done = cov[cp] = _life_cov(rows, now, cp, entry)
            ripe = bool(ripe and chain_ok and known >= A.MIN_GROUP and min_risk >= A.MIN_GROUP and due > 0
                        and done >= LIFE_DONE * due)
        if cp >= 168:
            chain_ok = chain_ok and ripe
        lo, hi = band[cp]
        out[cp] = {"s": res[cp]["survival"] if ripe else None,
                   "lo": round(lo, 4) if ripe and lo is not None else None,
                   "hi": round(hi, 4) if ripe and hi is not None else None,
                   "n_risk": n_risk, "min_risk": min_risk, "old": old, "known": known, "ripe": ripe}
    n_entered = sum(1 for r in rows if r["known_h"] is not None and r["known_h"] > (r["entry_h"] if entry else 0.0))
    return {"cp": out, "raw": res, "curve": curve, "steps": steps, "n_entered": n_entered, "life": cov}


def _last_ripe(tab):
    ripe = [cp for cp, v in tab["cp"].items() if v["ripe"]]
    return max(ripe) if ripe else None


def _pts(tab, cap=200):
    """The step curve of a group as [[age_h, survival], ...] from [0, 1], cut at its last shown checkpoint (with a
    closing point there) and thinned to about `cap` points; the last step before each checkpoint is always kept."""
    cut = _last_ripe(tab)
    pts = [[0.0, 1.0]]
    if cut is None:
        return pts
    curve = [(t, s) for t, s in tab["curve"] if t <= cut]
    if len(curve) > cap - 2:
        step = len(curve) / (cap - 2)
        idx = {int(i * step) for i in range(cap - 2)} | {len(curve) - 1}
        ts = [t for t, _s in curve]
        idx |= {j for j in (bisect.bisect_right(ts, cp) - 1 for cp in tab["cp"]) if j >= 0}
        curve = [curve[i] for i in sorted(idx)]
    pts += [[round(t, 3), round(s, 4)] for t, s in curve]
    if pts[-1][0] < cut:
        pts.append([float(cut), pts[-1][1]])
    return pts


def _kinds(con):
    return {r[0]: (r[1] or "", r[2]) for r in _rows(con, "SELECT wallet, owner, executable FROM wallet_kind")}


def _creator_groups(rows):
    by = {}
    for r in rows:
        if r["creator"]:
            by.setdefault(r["creator"], []).append(r)
    return by


def _sens_shares(con, rows):
    """{variant: rugs} over `rows` (which all have a crash read) for the crash rule's sensitivity variants, read from
    crash.sens ("70/5:1,90/5:0,80/3:1,80/10:1"). Internal: it only decides whether a rug share is printed as "about"."""
    want = {r["pool"] for r in rows}
    out = {}
    for pool, sens in _rows(con, "SELECT pool, sens FROM crash WHERE n_min > 0"):
        if pool not in want:
            continue
        for part in (sens or "").split(","):
            k, _, v = part.partition(":")
            if k and v in ("0", "1"):
                out[k] = out.get(k, 0) + int(v)
    return out


# ---------- the counts command (console only, for the main session) -------------------------------------------------

def db_path():
    """The tracker's database: the path the pages use when it is set, else the path of longtail/store.py. Nothing is
    created (store.path() would create the folder)."""
    if os.environ.get("LONGTAIL_DB"):
        return os.environ["LONGTAIL_DB"]
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, "survival.db")


def _ro(path):
    """A read-only connection (never creates a file); None when the database is not there."""
    if not os.path.isfile(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def _rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0   # Linux reports kilobytes
    except Exception:  # noqa: BLE001
        return 0.0


def _quart(vals):
    v = sorted(vals)
    if not v:
        return None
    return tuple(round(v[min(len(v) - 1, int(q * (len(v) - 1)))], 1) for q in (0.25, 0.5, 0.75))


def _pc(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def counts(con, now=None, out=print):
    """Print what the main session reads before the numbers go public: sizes, how old graduations were when we found
    them, survival as found against delayed entry (with the switch for silent pools off and on), how far each
    collection is, the top creators and sellers with full addresses (for the not_shown.txt review), time and memory.
    Reads only."""
    now = int(time.time() if now is None else now)
    rss0, t0 = _rss_mb(), time.perf_counter()
    rows = fates(con, silent_zero=False)
    t_f, rss1 = time.perf_counter() - t0, _rss_mb()
    out(f"graduations (n): {len(rows)}")
    b = [0, 0, 0, 0, 0]
    for r in rows:
        e = r["entry_h"]
        b[0 if e < 1 else 1 if e < 168 else 2 if e < 720 else 3 if e < 2160 else 4] += 1
    out(f"entry buckets: <1 h {b[0]} | 1 h-7 d {b[1]} | 7-30 d {b[2]} | 30-90 d {b[3]} | >90 d {b[4]}")
    out("discovery age per month (hours: quartile 1, median, quartile 3; n):")
    months = {}
    for r in rows:
        months.setdefault(_month(r["created_ts"] or 0), []).append(r["entry_h"])
    for m in sorted(months):
        q = _quart(months[m])
        out(f"  {m}: {q[0]} / {q[1]} / {q[2]}  (n {len(months[m])})")
    out(f"entry_dropped: {sum(1 for r in rows if r['known_h'] is not None and r['known_h'] <= r['entry_h'])}")
    t0 = time.perf_counter()
    A.km([(r["event"], r["last"]) for r in rows], CPS2, entry=[r["entry_h"] for r in rows])
    t_km = time.perf_counter() - t0
    shown = {}
    for sz in (False, True):
        rs = rows if not sz else fates(con, silent_zero=True)
        found, honest = _table(rs, now, CPS2, entry=False), _table(rs, now, CPS2, entry=True)
        shown[sz] = (found, honest)
        out(f"survival, silent_zero={'on' if sz else 'off'} (as found | delayed entry):")
        for cp in CPS2:
            f, h = found["cp"][cp], honest["cp"][cp]
            out(f"  {cp:>4} h: as found {_pc(found['raw'][cp]['survival'])} n_risk {f['n_risk']} old {f['old']} "
                f"ripe {int(f['ripe'])} | delayed {_pc(honest['raw'][cp]['survival'])} "
                f"band {_pc(h['lo'])}..{_pc(h['hi'])} n_risk {h['n_risk']} min_risk {h['min_risk']} old {h['old']} "
                f"known {h['known']} ripe {int(h['ripe'])}")
    out("shift from silent pools (R1), delayed entry, in points: " + ", ".join(
        f"{cp} h {100 * (shown[True][1]['raw'][cp]['survival'] - shown[False][1]['raw'][cp]['survival']):+.1f}"
        for cp in CPS2))
    out("life (day candles) due / done per long checkpoint: " + ", ".join(
        f"{cp} h {d} / {k}" for cp, (d, k) in shown[False][1]["life"].items()))
    n_life = _rows(con, "SELECT status, COUNT(*) FROM life GROUP BY status")
    out("life rows by status: " + (", ".join(f"{s} {n}" for s, n in n_life) or "none"))
    n_daily = _rows(con, "SELECT COUNT(*) FROM daily")
    out(f"daily rows: {n_daily[0][0] if n_daily else 0}")
    cr = _rows(con, "SELECT COUNT(*), SUM(n_min > 0), SUM(crash = 1 AND n_min > 0) FROM crash")
    out(f"crash rows: {cr[0][0] if cr else 0} (with minute candles {(cr[0][1] or 0) if cr else 0}, "
        f"rug {(cr[0][2] or 0) if cr else 0})")
    coh = [r for r in rows if _complete(r) and _age_h(r, now) >= 6]
    read = [r for r in coh if r["rug"] is not None]
    rug = sum(1 for r in read if r["rug"])
    out(f"rug share of the complete cohort >= 6 h: {rug} of {len(read)} = {_pc(rug / len(read) if read else None)} "
        f"(cohort {len(coh)})")
    sens = _sens_shares(con, read)
    out("rug share by sensitivity variant: " + (", ".join(
        f"{k} {_pc(v / len(read))}" for k, v in sorted(sens.items())) if read and sens else "none"))
    by_src = _rows(con, "SELECT src, COUNT(*), SUM(creator <> ''), SUM(pda = 1) FROM creators GROUP BY src")
    out("creators rows by src (rows, with an address, program-derived): " + (", ".join(
        f"{s} {n} / {k or 0} / {p or 0}" for s, n, k, p in by_src) or "none"))
    both = _rows(con, "SELECT SUM(a.creator = b.creator), SUM(a.creator <> b.creator) FROM creators a JOIN creators b "
                      "ON a.token = b.token WHERE a.src = 'gt' AND b.src = 'curve' AND a.creator <> '' "
                      "AND b.creator <> ''")
    out(f"'gt' vs 'curve' creator: same {(both[0][0] or 0) if both else 0}, different "
        f"{(both[0][1] or 0) if both else 0}")
    known = sum(1 for r in rows if r["creator"])
    out(f"graduations with a known creator: {known} of {len(rows)}")
    kinds = _kinds(con)
    out(f"wallet_kind rows: {len(kinds)}")
    ss = _rows(con, "SELECT COUNT(*), SUM(rugs_window), SUM(pools_sold) FROM seller_stats")
    n_ss, rw, ps = (ss[0][0], ss[0][1] or 0, ss[0][2] or 0) if ss else (0, 0, 0)
    out(f"seller_stats rows: {n_ss}; base share (rugs in the window / tokens sold early): {rw} / {ps} = "
        f"{_pc(rw / ps if ps else None)}")
    cs = _rows(con, "SELECT COUNT(*), COUNT(DISTINCT pool) FROM crash_sellers")
    out(f"crash_sellers rows: {cs[0][0] if cs else 0} (pools {cs[0][1] if cs else 0})")
    cap = _capture(con)
    out("capture: " + (", ".join(f"{k} {v}" for k, v in cap.items()) if cap else "none"))
    capn = _rows(con, "SELECT COUNT(*), MIN(read_ts - hour_ts), MAX(read_ts - hour_ts) FROM capture")
    out(f"capture rows: {capn[0][0] if capn else 0}"
        + (f" (read {capn[0][1] // 3600} to {capn[0][2] // 3600} h after the hour)" if capn and capn[0][0] else ""))
    ch = _rows(con, "SELECT COUNT(*), SUM(ours = 1), COUNT(DISTINCT day) FROM chain_cohort")
    out(f"chain_cohort rows: {ch[0][0] if ch else 0} (ours {(ch[0][1] or 0) if ch else 0}, days "
        f"{ch[0][2] if ch else 0}); in the sample: {sum(1 for r in rows if r['chain'])}, chain-only "
        f"{sum(1 for r in rows if not r['ours'])}")
    out("capture_days per month (src: days, sum):")
    cd = _rows(con, "SELECT substr(day, 1, 7), src, COUNT(*), SUM(n) FROM capture_days GROUP BY 1, 2 ORDER BY 1, 2")
    for m, src, nd, sn in cd:
        out(f"  {m} {src}: {nd} days, {sn}")
    if not cd:
        out("  none")
    hidden = not_shown()
    out(f"top {TOP_N} creators (address, graduations, died within a day, rugs / with a crash read, listable):")
    top = sorted(_creator_groups(rows).items(), key=lambda kv: (-len(kv[1]), kv[0]))[:TOP_N]
    for w, items in top:
        h = _history(items, now, 0)
        out(f"  {w} {h['n']} {h['died_24h']}/{h['old_24h']} {h['rugs']}/{h['rugs_known']} "
            f"listable={int(_listable(w, kinds.get(w), hidden))}")
    if not top:
        out("  none")
    out(f"top {TOP_N} sellers (address, rugs in the window, tokens sold early, usd, listable):")
    sel = _rows(con, "SELECT wallet, rugs_window, pools_sold, usd_window FROM seller_stats WHERE rugs_window > 0 "
                     "ORDER BY rugs_window DESC, pools_sold, wallet LIMIT ?", (TOP_N,))
    for w, r_w, p_s, usd in sel:
        out(f"  {w} {r_w} {p_s} {round(usd or 0)} listable={int(_listable(w, kinds.get(w), hidden))}")
    if not sel:
        out("  none")
    out(f"time: fates {t_f:.2f} s, one km call on all rows {t_km:.3f} s")
    block = globals().get("compute")
    if block is not None:
        t0 = time.perf_counter()
        block(con, now, rows)
        out(f"time: compute {time.perf_counter() - t0:.2f} s")
    out(f"peak RSS: {rss0:.0f} MB at start, {rss1:.0f} MB after fates, {_rss_mb():.0f} MB at the end")


def _capture(con):
    """What the list still returned a week after the hours we watched live (the capture reads at 7 days or later, the
    earliest such read per hour and DEX), or None when there is no such read yet."""
    best = {}
    for hour, dex, read, ours, _found, ours_found, extra, alive7, alive7_found in _rows(
            con, "SELECT hour_ts, dex, read_ts, ours, found, ours_found, extra, ours_alive7, alive7_found FROM capture "
                 "ORDER BY hour_ts, dex, read_ts"):
        if read - hour >= 7 * DAY and (hour, dex) not in best:
            best[(hour, dex)] = (ours or 0, ours_found or 0, extra or 0, alive7 or 0, alive7_found or 0)
    if not best:
        return None
    ours, ours_found, extra, alive7, alive7_found = (sum(v[i] for v in best.values()) for i in range(5))
    dead7 = ours - alive7

    def share(a, b):
        return round(a / b, 4) if b else None
    return {"since_ts": min(h for h, _d in best), "hours": len({h for h, _d in best}), "ours": ours,
            "still_listed_7d": share(ours_found, ours), "alive7_still_listed": share(alive7_found, alive7),
            "dead7_still_listed": share(ours_found - alive7_found, dead7), "missed_live": share(extra, ours + extra)}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m longtail.lt2",
                                 description="Graduation Survival: read-only counts of the tracker database.")
    ap.add_argument("--counts", action="store_true", help="print the counts (the only command)")
    ap.add_argument("--db", help="path of survival.db (default: the tracker's own database)")
    a = ap.parse_args(argv)
    if not a.counts:
        ap.print_help()
        return 2
    path = a.db or db_path()
    con = _ro(path)
    if con is None:
        print(f"no readable database at {path}")
        return 1
    try:
        counts(con)
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
