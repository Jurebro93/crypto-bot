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
