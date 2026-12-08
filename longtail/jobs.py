"""The one long-running loop of the hackathon data collection (run_longtail.py jobs), with its call budget.

Owner, 1.12.2026: "iskoristi ključ do kraja, prikupi što više podataka" (plan A + B + C approved).
Owner, 7.12.2026: spend the whole key (500,000 calls to 31.12., 500 a minute) by 25.12., on data that makes the
Graduation Survival Tracker as strong as possible and is useful for MemeSonar afterwards.

  live      (all day)   discovery of graduations (pump.fun every minute, letsbonk / bags every 5 min), re-reads, the
                        7-day hourly path, and per live pool: snipers + 1-second candles at 35 min, minute candles of
                        the first 6 h at 6 h, holder counts at 24 h; trending pools every 10 min.   ~7k a day, never
                        starved
  hist      (01-06 CET) history: graduations of every launchpad hour by hour back to HIST_SINCE (PumpSwap's start),
                        each with its hourly path. A launchpad that returns no graduation for HIST_EMPTY_DAYS days in a
                        row (it did not exist yet) is marked finished. When every launchpad is finished the step returns
                        at once and logs once a night (no busy loop).
  deep_hist (all day)   per historical graduation what live pools get: first 30 minutes of trades (snipers; only for
                        pools under ~30 days, the trades API has no older window), first 6 h in minute candles, first
                        15 min in second candles, holders at graduation / +24 h. Newest first.
  wallet    (all day)   MemeSonar wallets, labelled cg_hackathon (longtail/wallets.py): top-trader PnL for graduations
                        that reached 1.5x, MemeSonar's midcap / veliki lists (every few days), 24 h movers over +50 % and
                        midcap pumps; a per-wallet aggregate across tokens.

Pacing (Budget.plan): each UTC day a target = (STOP_AT - used this month at the start of the day) / days left to
SPEND_BY (inclusive); after SPEND_BY whatever is left, then stop. Live first; history gets at most what is left after
live and a small floor for the rest (REST_MIN); deep_hist and wallets share the rest 75 / 25, and the share one of them
does not use goes to the other. Behind target, the next day's target grows by itself (it is recomputed from what is
left). Everything stops at STOP_AT calls used this month or when /key says fewer than RESERVE calls remain.
Requests are spaced 0.15 s (~400 a minute, under the plan's 500); deep_hist / wallets run in small batches with a
pause between, and the process runs niced (ops/cpuguard may pause it as well).

Owner, 8.12.2026: "Skupljaj samo ono što stranice čitaju" (longtail/paused.py, switches in longtail/config.json).
Off unless switched on: the 1-second candles, the holder counts, the trending snapshots, the stored trades of the
first 30 minutes (the sniper summary is still computed) and the top-trader PnL with its aggregate. A read that is off
is still walked in its old place and order, without the call: the pool or token is noted and the call is counted as
not made (paused_calls). Budget counts those as spent (target, plan, stop), so history, the minute candles, the
sniper reads and the pump trades get exactly the allowance they had, and the calls not made are spent on nothing.
"""
import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from longtail import collect, deep, store
from longtail import gecko as G
from longtail import paused as P
from longtail import wallets

ZG = ZoneInfo("Europe/Zagreb")
STOP_AT = int(os.environ.get("LONGTAIL_STOP_AT", "499000"))
SPEND_BY = os.environ.get("LONGTAIL_SPEND_BY", "2026-12-25")
RESERVE = int(os.environ.get("LONGTAIL_RESERVE", "1000"))          # /key remaining below this: stop
HIST_NIGHT = int(os.environ.get("LONGTAIL_HIST_NIGHT", "25000"))
HIST_SINCE = os.environ.get("LONGTAIL_HIST_SINCE", "2025-03-15")   # PumpSwap went live in March 2025
HIST_EMPTY_DAYS = int(os.environ.get("LONGTAIL_HIST_EMPTY_DAYS", "7"))
LIVE_DAY = int(os.environ.get("LONGTAIL_LIVE_DAY", "7000"))        # live estimate before a day has its own count
REST_MIN = int(os.environ.get("LONGTAIL_REST_MIN", "4000"))        # deep_hist + wallets never get less than this
WALLET_DAY = int(os.environ.get("LONGTAIL_WALLET_DAY", "8000"))     # hard cap of wallet calls a day
SHARES = {"deep_hist": 0.75, "wallet": 0.25}
BATCH = int(os.environ.get("LONGTAIL_DEEP_BATCH", "40"))           # calls per deep_hist / wallet step
SNIPER_PAGES = int(os.environ.get("LONGTAIL_DEEP_SNIPER_PAGES", "15"))
OTHER_DEXES = ("raydium", "meteora-damm-v2")   # letsbonk / bags graduations (collect.LAUNCHPADS)
DEXES = ("pumpswap",) + OTHER_DEXES
DEX_LP = {dex: lp for lp, (dex, _s) in collect.LAUNCHPADS.items()}


def _utc_day(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc).date()


def day_target(left, today, spend_by=None):
    """Calls to spend on `today` (a date): what is left split evenly over the days to spend_by inclusive; after
    spend_by, everything that is left."""
    spend_by = spend_by or date.fromisoformat(SPEND_BY)
    if left <= 0:
        return 0
    days = (spend_by - today).days + 1
    if days <= 0:
        return int(left)
    return int(-(-left // days))


def split_rest(rest, used, idle):
    """{job: cap} for deep_hist and wallets out of `rest`: 75 / 25, and a job that has nothing to do (idle) leaves its
    unused share to the other. used: {job: calls today}."""
    caps = {j: rest * s for j, s in SHARES.items()}
    for j, other in (("deep_hist", "wallet"), ("wallet", "deep_hist")):
        if idle.get(other):
            caps[j] = max(caps[j], rest - used.get(other, 0))
    return {j: int(max(0, c)) for j, c in caps.items()}


class Budget:
    def __init__(self, con, gk):
        self.con, self.gk = con, gk
        self.job = "live"
        gk.on_call = self._count
        self.used_month = None      # from /key
        self.remaining = None       # from /key
        self._ours_at_check = 0     # our month counter when /key was read (calls since then are added)
        self._checked = 0

    def _count(self, _path):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.con.execute("INSERT INTO calls VALUES (?,?,1) ON CONFLICT(day, job) DO UPDATE SET n = n + 1",
                         (day, self.job))

    def today(self, job=None, now=None):
        day = _utc_day(now).isoformat()
        if job is None:
            r = self.con.execute("SELECT SUM(n) FROM calls WHERE day=?", (day,)).fetchone()
        else:
            r = self.con.execute("SELECT n FROM calls WHERE day=? AND job=?", (day, job)).fetchone()
        return (r[0] if r else 0) or 0

    def _ours_month(self, now=None):
        m = _utc_day(now).strftime("%Y-%m")
        r = self.con.execute("SELECT SUM(n) FROM calls WHERE day LIKE ?", (m + "%",)).fetchone()
        return (r[0] if r else 0) or 0

    def night_used(self):
        """hist calls since the start of the current Zagreb night window."""
        z = datetime.now(ZG)
        start = z.replace(hour=1, minute=0, second=0, microsecond=0)
        day = start.astimezone(timezone.utc).strftime("%Y-%m-%d")
        r = self.con.execute("SELECT SUM(n) FROM calls WHERE job='hist' AND day>=?", (day,)).fetchone()
        return r[0] or 0

    def check(self):
        if time.time() - self._checked < 3600 and self.used_month is not None:
            return
        self._checked = time.time()
        job, self.job = self.job, "meta"
        try:
            k = G.key_usage(self.gk)
            self.used_month = int(k.get("current_total_monthly_calls") or 0)
            rem = k.get("current_remaining_monthly_calls")
            self.remaining = int(rem) if rem is not None else None
            self._ours_at_check = self._ours_month()
            store.kv_set(self.con, "key_usage", k)
        except Exception as e:  # noqa: BLE001
            print("key check failed:", e, flush=True)
        finally:
            self.job = job

    def used_now(self, now=None):
        """Calls used this month: the last /key reading plus what we counted since; our own counter without one."""
        ours = self._ours_month(now)
        if self.used_month is None:
            return ours
        return self.used_month + max(0, ours - self._ours_at_check)

    def not_made_month(self, now=None, before=None):
        """Calls this month that a paused read did not make (longtail/paused.py); `before`: only days before it."""
        return P.not_made(self.con, month=_utc_day(now).strftime("%Y-%m"), before=before)

    def stopped(self, now=None):
        # the calls not made count as used here too: the collection stops where it would have stopped with them
        if self.used_now(now) + self.not_made_month(now) >= STOP_AT:
            return True
        if self.remaining is not None:
            since = max(0, self._ours_month(now) - self._ours_at_check)
            return self.remaining - since <= RESERVE
        return False

    def target(self, now=None):
        """Today's target, fixed at the first reading of the UTC day (stored as pace:target:<day> for the API page)."""
        day = _utc_day(now)
        key = f"pace:target:{day.isoformat()}"
        v = store.kv_get(self.con, key)
        if v is not None:
            return int(v)
        start_used = max(0, self.used_now(now) - self.today(now=now))
        # 8.12.: what a paused read did not call on earlier days counts as used, or every day under its target would
        # raise the next targets and the calls would be spent on something else
        start_used += self.not_made_month(now, before=day.isoformat())
        t = day_target(STOP_AT - start_used, day)
        store.kv_set(self.con, key, t)
        return t

    def plan(self, now=None, hist_done=False):
        """{job: calls it may still spend today} for hist, deep_hist and wallet (live is never limited here)."""
        now = now if now is not None else time.time()
        tgt = self.target(now)
        day, yday = _utc_day(now).isoformat(), (_utc_day(now) - timedelta(days=1)).isoformat()
        # 8.12.: a call a paused read did not make counts against its job exactly like a call made, so no other job
        # gets a larger allowance because of it (longtail/paused.py)
        used = {j: self.today(j, now) + P.not_made(self.con, day=day, job=j)
                for j in ("live", "hist", "deep_hist", "wallet")}
        made = self.today(now=now)
        spent = made + P.not_made(self.con, day=day)
        y = self.con.execute("SELECT n FROM calls WHERE day=? AND job='live'", (yday,)).fetchone()
        y_live = ((y[0] if y else 0) or 0) + P.not_made(self.con, day=yday, job="live")
        live_exp = max(used["live"], y_live or LIVE_DAY)
        other = spent - sum(used.values())                     # meta, makro, ...: already spent, counted as is
        hist_cap = 0 if hist_done else min(HIST_NIGHT, max(0, tgt - live_exp - other - REST_MIN))
        z = datetime.fromtimestamp(now, ZG)
        night_over = z.hour >= 6 and z.date() == _utc_day(now)   # this UTC day's window (01-06 CET) has passed
        hist_exp = used["hist"] if (hist_done or night_over) else max(used["hist"], hist_cap)
        rest = max(0, tgt - live_exp - hist_exp - other)
        idle = {j: store.kv_get(self.con, f"idle:{j}:{_utc_day(now).isoformat()}") == "1" for j in SHARES}
        caps = split_rest(rest, used, idle)
        # spread over the day: what may be spent by now is the cap times the share of the day gone, plus one hour
        frac = min(1.0, ((now % 86400) + 3600) / 86400)
        out = {"target": tgt, "spent": made, "paused": spent - made, "rest": rest,
               "hist": max(0, hist_cap - used["hist"])}
        for j, c in caps.items():
            cap = min(c, WALLET_DAY) if j == "wallet" else c
            out[j] = max(0, int(cap * frac) - used[j])
        return out

    def set_idle(self, job, now=None, idle=True):
        store.kv_set(self.con, f"idle:{job}:{_utc_day(now).isoformat()}", "1" if idle else "0")


def night():
    return 1 <= datetime.now(ZG).hour < 6


def live_deep(con, gk, now):
    """Deep reads for pools we saw being born (first seen within an hour of creation)."""
    q = lambda sql, *a: con.execute(sql, a).fetchall()  # noqa: E731
    young = "first_seen_ts - created_ts < 3600 AND fdv0 >= 20000"
    sec, hol = P.on("seconds"), P.on("holders")   # 8.12.: off unless longtail/config.json turns them on
    for r in q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND created_ts > ? AND pool NOT IN "
               "(SELECT pool FROM snipers)", now - 35 * 60, now - 20 * 3600):
        deep.snipers(con, gk, r["pool"])
        if sec:
            deep.seconds(con, gk, r["pool"])
        else:
            P.skip(con, "live", "seconds", r["pool"], now)
    for r in q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND pool NOT IN (SELECT pool FROM early)",
               now - 6 * 3600 - 300):
        deep.early(con, gk, r["pool"])
    noted = "" if hol else " AND pool NOT IN (SELECT id FROM paused_seen WHERE kind = 'holders')"
    try:
        due = q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND created_ts > ? AND pool NOT IN "
                f"(SELECT pool FROM holders){noted}", now - 24 * 3600, now - 6 * 86400)
    except sqlite3.Error:
        if hol:
            raise
        due = []   # the notes cannot be read: nothing is passed over or counted; the reads above are already done
    for r in due:
        if hol:
            deep.holders(con, gk, r["pool"])
        else:
            P.skip(con, "live", "holders", r["pool"], now)
    con.commit()


def trending_step(con, gk, now):
    """The trending pools of this moment (2 calls). 8.12.: nothing reads the table, so off unless the switch trending
    is on (longtail/paused.py); the two calls are then counted as not made. Returns True when the snapshot was read."""
    if P.on("trending"):
        deep.trending_snap(con, gk, now)
        return True
    P.note(con, "live", "trending", 2, now)
    return False


# ---------- history --------------------------------------------------------------------------------------------------

def _since_ts():
    return datetime.fromisoformat(HIST_SINCE).replace(tzinfo=timezone.utc).timestamp()


def _hist_ts(con, dex, now):
    """Oldest moment the history of `dex` covers (absolute, so the days between two nights leave no gap). Older
    databases stored hours-ago (hist:<dex>): taken as of now, which can only overlap, never skip."""
    v = store.kv_get(con, f"hist:{dex}:ts")
    if v is not None:
        return float(v)
    return now - int(store.kv_get(con, f"hist:{dex}", 168)) * 3600


def dex_done(con, dex, now=None):
    now = now if now is not None else time.time()
    return store.kv_get(con, f"hist:{dex}:done") == "1" or _hist_ts(con, dex, now) <= _since_ts()


def hist_done(con, now=None):
    return all(dex_done(con, d, now) for d in DEXES)


def hist_step(con, gk, rpc, log, now=None):
    """One hour of history for one unfinished launchpad (round robin), then the paths of what it found.
    Returns False at once (no call, one log line a night) when every launchpad has reached its start."""
    now = now if now is not None else time.time()
    open_ = [d for d in DEXES if not dex_done(con, d, now)]
    if not open_:
        z = datetime.fromtimestamp(now, ZG).date().isoformat()
        if store.kv_get(con, "hist:idle_logged") != z:
            store.kv_set(con, "hist:idle_logged", z)
            log(f"hist: every launchpad is back to its start ({HIST_SINCE} or its first graduation); nothing to do "
                "tonight")
        return False
    turn = int(store.kv_get(con, "hist:turn", 0))
    dex = open_[turn % len(open_)]
    store.kv_set(con, "hist:turn", turn + 1)
    ts = _hist_ts(con, dex, now)
    h = max(0, int(-(-(now - ts) // 3600)))          # whole hours ago, rounded up: the window touches ts, no gap
    collect.backfill(con, gk, None, h, h + 1, pages=10, log=lambda *_: None, dex=dex, finish=False)
    t0, t1 = now - (h + 1) * 3600, now - h * 3600
    found = con.execute("SELECT COUNT(*) FROM pools WHERE dex=? AND launchpad=? AND created_ts>=? AND created_ts<?",
                        (dex, DEX_LP[dex], int(t0), int(t1) + 1)).fetchone()[0]
    store.kv_set(con, f"hist:{dex}:ts", t0)
    store.kv_set(con, f"hist:{dex}", h + 1)
    empty = 0 if found else int(store.kv_get(con, f"hist:{dex}:empty_h", 0)) + 1
    store.kv_set(con, f"hist:{dex}:empty_h", empty)
    if empty >= HIST_EMPTY_DAYS * 24:
        store.kv_set(con, f"hist:{dex}:done", 1)
        log(f"hist {dex}: no graduation in {HIST_EMPTY_DAYS} days back to "
            f"{datetime.fromtimestamp(t0, timezone.utc):%Y-%m-%d}: finished")
    collect.finalize(con, gk, now, limit=60)
    collect.set_grad_price(con)
    con.commit()
    day = datetime.fromtimestamp(t0, timezone.utc).date().isoformat()
    if store.kv_get(con, f"hist:{dex}:logday") != day:
        store.kv_set(con, f"hist:{dex}:logday", day)
        log(f"hist {dex}: back to {day} ({h + 1} h), calls this process {gk.calls}")
    return True


# ---------- deep history ---------------------------------------------------------------------------------------------

class Guard:
    """Learns an age limit for a read whose data CoinGecko stops keeping for old pools: GUARD_RUN empty answers in a
    row (newest first, so ages only grow) set the limit at the youngest age of that run; one answer with data resets
    the run. Stored in kv (dh:<kind>:...), so a restart does not pay for the same lesson twice."""
    RUN = int(os.environ.get("LONGTAIL_DEEP_GUARD_RUN", "50"))

    def __init__(self, con, kind):
        self.con, self.kind = con, kind

    def max_age_d(self):
        v = store.kv_get(self.con, f"dh:{self.kind}:max_age_d")
        return float(v) if v is not None else None

    def note(self, age_d, had_data):
        k = f"dh:{self.kind}"
        if had_data:
            store.kv_set(self.con, k + ":run", 0)
            return
        run = int(store.kv_get(self.con, k + ":run", 0)) + 1
        first = float(store.kv_get(self.con, k + ":run_age", age_d)) if run > 1 else age_d
        store.kv_set(self.con, k + ":run", run)
        store.kv_set(self.con, k + ":run_age", first)
        if run >= self.RUN:
            store.kv_set(self.con, k + ":max_age_d", round(first, 2))


HIST_POOLS = ("fdv0 >= 20000 AND created_ts < :old AND NOT (first_seen_ts - created_ts < 3600 AND created_ts > :week)")


def deep_due(con, kind, now, limit=20, max_age_d=None, min_age_d=None, skip_noted=False):
    """Historical graduations (not the live ones, live_deep reads those) without a `kind` read, newest first.
    skip_noted (the read is off, longtail/paused.py): also without a note that the read was passed over."""
    table = {"snipers": "snipers", "early": "early", "seconds": "seconds", "holders": "holders"}[kind]
    a = {"old": int(now - 86400), "week": int(now - 7 * 86400), "lim": limit, "kind": kind,
         "oldest": int(now - max_age_d * 86400) if max_age_d is not None else 0,
         "youngest": int(now - min_age_d * 86400) if min_age_d is not None else int(now)}
    noted = "AND NOT EXISTS (SELECT 1 FROM paused_seen s WHERE s.kind = :kind AND s.id = p.pool) " if skip_noted else ""
    return [r[0] for r in con.execute(   # NOT EXISTS: a primary-key probe per pool, walking pools_created newest first
        f"SELECT pool FROM pools p WHERE {HIST_POOLS} AND created_ts >= :oldest AND created_ts <= :youngest AND NOT "
        f"EXISTS (SELECT 1 FROM {table} x WHERE x.pool = p.pool) {noted}ORDER BY created_ts DESC LIMIT :lim",
        a).fetchall()]


_FIN = {"t": 0.0}


def deep_hist_step(con, gk, max_calls=BATCH, now=None, out=None):
    """Up to about max_calls calls of deep reads for historical graduations. Returns the calls used (0: nothing due).
    Order: paths first (the survival curve needs them), then snipers (only < 30 days: the trades API has no older
    window), minute candles of the first 6 h, second candles of the first 15 min, holders.
    8.12.: second candles and holders are off unless their switch is on (longtail/paused.py). A pool whose turn it is
    is then noted and counted as one call not made, out of the same max_calls, with no request; out["paused"] is how
    many (the caller treats the step as busy)."""
    now = now if now is not None else time.time()
    start = gk.calls
    passed = [0]
    left = lambda: max_calls - (gk.calls - start) - passed[0]  # noqa: E731
    if abs(now - _FIN["t"]) >= 60:   # paths and graduation prices: once a minute is enough (two table scans)
        _FIN["t"] = now
        collect.finalize(con, gk, now, limit=max(1, max_calls // 4))
        collect.set_grad_price(con)
    for pool in deep_due(con, "snipers", now, limit=4, max_age_d=29.5):
        if left() <= 0:
            break
        created = con.execute("SELECT created_ts FROM pools WHERE pool=?", (pool,)).fetchone()[0]
        period = deep.trades_period(created, now)
        if period is None:
            continue
        deep.snipers(con, gk, pool, max_pages=min(SNIPER_PAGES, max(1, left())), period=period)
    reads = (("early", lambda p: deep.early(con, gk, p), "SELECT n_min FROM early WHERE pool=?"),
             ("seconds", lambda p: deep.seconds(con, gk, p), "SELECT n FROM seconds WHERE pool=?"),
             ("holders", lambda p: deep.holders(con, gk, p, any_age=True),
              "SELECT COALESCE(at_grad, at_24h, max_7d) FROM holders WHERE pool=?"))
    for kind, read, check in reads:
        g = Guard(con, kind)
        off = kind in ("seconds", "holders") and not P.on(kind)
        try:
            due = deep_due(con, kind, now, limit=max(1, left()), max_age_d=g.max_age_d(), skip_noted=off)
        except sqlite3.Error:
            if not off:
                raise
            due = []   # the notes cannot be read: nothing is passed over or counted, the step goes on
        for pool in due:
            if left() <= 0:
                break
            if off:
                if P.skip(con, "deep_hist", kind, pool, now):
                    passed[0] += 1
                continue
            read(pool)
            created = con.execute("SELECT created_ts FROM pools WHERE pool=?", (pool,)).fetchone()[0]
            r = con.execute(check, (pool,)).fetchone()
            g.note((now - created) / 86400, bool(r and r[0]))
    con.commit()
    if out is not None:
        out["paused"] = passed[0]
    return gk.calls - start


# ---------- wallets --------------------------------------------------------------------------------------------------

def wallet_step(con, icon, gk, now=None, max_calls=BATCH, out=None):
    """Top-trader PnL for every candidate token (graduations >= 1.5x, MemeSonar's lists, 24 h movers, pumps), trades
    around midcap pumps, and (every 6 h, no call) the per-wallet aggregate across tokens. Returns calls used.
    8.12.: the top-trader PnL and its aggregate are off unless the switch top_traders is on (longtail/paused.py):
    nothing reads i2_cg_pnl / i2_cg_tok / i2_cg_wallet. A candidate whose turn it is is then noted (in the tracker's
    database, at its usual refresh) and counted as one call not made out of the same max_calls; out["paused"] is how
    many. The trades around midcap pumps (i2_trades, which the wallet analysis reads) run as before, in what is left."""
    now = now if now is not None else time.time()
    start = gk.calls
    wallets.ensure(icon)
    pnl_on = P.on("top_traders")
    passed = {} if pnl_on else P.seen(con, "top_traders")
    noted = 0
    cands = wallets.candidates(con, now)
    for c in wallets.due_candidates(icon, cands, now, limit=max(1, max_calls), also_read=passed):
        if gk.calls - start + noted >= max_calls:
            break
        if not pnl_on:
            if P.skip(con, "wallet", "top_traders", c["token"], now):
                noted += 1
            continue
        wallets.note_token(icon, c, now)
        wallets.pnl(icon, gk, c["token"], now)
    if noted:
        con.commit()
    if out is not None:
        out["paused"] = noted
    if gk.calls - start + noted < max_calls:
        try:
            evs = wallets.due_events(icon, limit=2)
        except sqlite3.Error:   # no i2_events table (a wallet DB without MemeSonar's event pass)
            evs = []
        for ev in evs:
            wallets.event_trades(icon, gk, ev["eid"], ev["token"], ev["t0"])
    if pnl_on and now - float(wallets.kv(icon, "agg_ts", 0)) > 6 * 3600:
        wallets.aggregate(icon, now)
    return gk.calls - start


# ---------- the loop -------------------------------------------------------------------------------------------------

def run(gk, rpc, log=print):
    try:
        os.nice(10)   # a background job: the web app and the money path go first (ops/cpuguard may also pause us)
    except (AttributeError, OSError):
        pass
    con = store.connect()
    b = Budget(con, gk)
    icon = None
    try:
        from insajderi import store as istore
        icon = istore.connect()
        icon.row_factory = sqlite3.Row
    except Exception as e:  # noqa: BLE001  the collector runs without MemeSonar's wallet DB (e.g. a judge's machine)
        log("insajderi.db not available, wallet part off:", e)
    nxt = {}

    def due(name, every):
        now = time.time()
        if now >= nxt.get(name, 0):
            nxt[name] = now + every
            return True
        return False

    while True:
        now = time.time()
        pause = 5
        try:
            b.check()
            if b.stopped():
                log(f"budget: {b.used_now()} calls used, {b.not_made_month()} not made on purpose (stop at {STOP_AT}, "
                    f"reserve {RESERVE}), collection paused")
                time.sleep(3600)
                continue
            b.job = "live"
            if due("discover", 60):
                n = collect.discover(con, gk, rpc, now, pages=1)
                if due("discover_other", 300):
                    for dex in OTHER_DEXES:
                        n += collect.discover(con, gk, rpc, now, pages=1, dex=dex)
                if n:
                    log(time.strftime("%H:%M:%S"), "new graduations:", n)
            if due("refresh", 300):
                collect.refresh(con, gk, now)
            if due("finalize", 3600):
                collect.finalize(con, gk, now)
            if due("deep", 300):
                live_deep(con, gk, now)
            if due("trending", 600):
                trending_step(con, gk, now)
            done = hist_done(con, now)
            plan = b.plan(now, hist_done=done)
            if due("pace_log", 3600):
                log("pace: target {target}, spent {spent}, not made on purpose {paused}, hist {hist}, "
                    "deep_hist {deep_hist}, wallet {wallet} left now".format(**plan))
            if night() and not done and plan["hist"] > 0 and b.night_used() < HIST_NIGHT:
                b.job = "hist"
                if hist_step(con, gk, rpc, log, now):
                    con.commit()
                    continue      # history runs back to back inside the window
            if plan["deep_hist"] > 0:
                b.job = "deep_hist"
                st = {}
                used = deep_hist_step(con, gk, min(BATCH, plan["deep_hist"]), now, out=st)
                busy = bool(used or st.get("paused"))   # a step that only passed over paused reads used its share too
                b.set_idle("deep_hist", now, idle=not busy)
                pause = 1 if busy else 5
            if icon is not None and plan["wallet"] > 0 and due("wallet", 60):
                b.job = "wallet"
                st = {}
                used = wallet_step(con, icon, gk, now, min(BATCH, plan["wallet"]), out=st)
                b.set_idle("wallet", now, idle=not (used or st.get("paused")))
        except Exception as e:  # noqa: BLE001  a bad answer must not stop a two-week collection
            log("error:", repr(e)[:300])
        b.job = "live"
        con.commit()
        time.sleep(pause)
