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

Owner, 8.12.2026 (Graduation Survival 2): what the richer tracker reads is collected by five more jobs, each counted
under its own name in `calls` and switched in longtail/config.json:

  creator   the token's creator from the pump.fun curve account and the wallet check (longtail/creators.py): Solana
            RPC only, no CoinGecko call, so it does not wait for the allowance. Its GT pass (CoinGecko's token info,
            1 call a token, for every graduation) runs last in the turn, inside the allowance, counted as "creator".
  capture   what CoinGecko's list still returns for the creation hours we watched (longtail/capture.py).
  life      day candles of graduations alive after their first week, to 90 days (longtail/life.py).
  crash     the rug flag from the minute candles of the first 6 h, for graduations read before the flag existed
            (deep.crash_step); new pools get it with their minute read, at no extra call.
  cohort    another module's step (longtail/kohorta.py, the on-chain sample); skipped when the module is not there.
  sellers   01-06 CET only, no CoinGecko call: who sold right before a rug and how often each wallet sells early,
            from the stored trades of the first 30 minutes (longtail/sellers.py). One pass a night at most, in
            slices of a few seconds between the loop's other steps, so live discovery keeps its minute.

Their place in the plan is one slot, "lt2", served before history and before deep_hist / wallets. Until the kv flag
lt2:backfill_done it is a fixed slot: min(LT2_DAY, target - live - other - REST_MIN) calls a UTC day, used back to
back at any hour (the reads are resumable: every pool, hour or token has a status row). What history or deep_hist
spent earlier that day is not taken off it, so a backfill day may end above its target; the later targets are
recomputed from what is left, and STOP_AT / RESERVE stop everything as before. After the flag: LT2_DAILY calls a day,
spread over the day like deep_hist. A job that is switched off is idle: its share goes back to the others, and nothing
is counted as "not made". The slot is held back from history and deep_hist / wallets only while the loop reports that
the lt2 jobs are reading: when none of them has read anything from CoinGecko for LT2_IDLE_S (nothing due, or a job
that keeps failing), the others get their usual share until an lt2 job reads again; the lt2 jobs keep their allowance.
The day-candle candidates are built once after a start and then once a night (01-06 CET).
"""
import importlib
import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from longtail import collect, deep, kljuc, store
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
# 10.12. (Helius plan, review): holders reads a live pass makes at most (oldest first). Switching holders back on
# made every young pool it had passed over due at once (a few hundred), all read in one write transaction of
# survival.db while discover and refresh waited; the rest come on the next 5-minute pass.
LIVE_HOLDERS = int(os.environ.get("LONGTAIL_LIVE_HOLDERS", "20"))
OTHER_DEXES = ("raydium", "meteora-damm-v2")   # letsbonk / bags graduations (collect.LAUNCHPADS)
DEXES = ("pumpswap",) + OTHER_DEXES
DEX_LP = {dex: lp for lp, (dex, _s) in collect.LAUNCHPADS.items()}
# Graduation Survival 2 (8.12.): the jobs of the "lt2" slot (switches of the same names in longtail/config.json)
LT2_JOBS = ("life", "crash", "creator", "capture", "cohort", "dumpers")
LT2_DAY = int(os.environ.get("LONGTAIL_LT2_DAY", "30000"))        # the fixed slot of a backfill day (at most)
LT2_DAILY = int(os.environ.get("LONGTAIL_LT2_DAILY", "1500"))     # a day's allowance once the backfill is done
LT2_FLAG = "lt2:backfill_done"
LT2_COOL_S = 600      # a job whose step failed waits this long (one bad answer never spins the loop)
LT2_PASS_S = 20       # no further lt2 step is started in a pass that already took this long: live discovery is next
LT2_CAPTURE_DAY = int(os.environ.get("LONGTAIL_LT2_CAPTURE_DAY", "1500"))   # capture never takes more of a day's slot
LT2_IDLE_S = 900      # no CoinGecko read by any lt2 job for this long: the slot is not held back from the others
CREATOR_RPC = 10      # Solana RPC calls per pass of the creator job (100 tokens each)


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
        self.deny = False           # True: a request is refused before it is sent (a step called with no allowance)

    def _count(self, _path):
        if self.deny:
            raise RuntimeError(f"no call allowance left for {self.job}")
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
        """{job: calls it may still spend today} for lt2, hist, deep_hist and wallet (live is never limited here).
        lt2 (the Graduation Survival 2 jobs, LT2_JOBS) comes first: history and the rest get what is left after it."""
        now = now if now is not None else time.time()
        tgt = self.target(now)
        day, yday = _utc_day(now).isoformat(), (_utc_day(now) - timedelta(days=1)).isoformat()
        # 8.12.: a call a paused read did not make counts against its job exactly like a call made, so no other job
        # gets a larger allowance because of it (longtail/paused.py)
        used = {j: self.today(j, now) + P.not_made(self.con, day=day, job=j)
                for j in ("live", "hist", "deep_hist", "wallet")}
        used["lt2"] = sum(self.today(j, now) + P.not_made(self.con, day=day, job=j) for j in LT2_JOBS)
        made = self.today(now=now)
        spent = made + P.not_made(self.con, day=day)
        y = self.con.execute("SELECT n FROM calls WHERE day=? AND job='live'", (yday,)).fetchone()
        y_live = ((y[0] if y else 0) or 0) + P.not_made(self.con, day=yday, job="live")
        live_exp = max(used["live"], y_live or LIVE_DAY)
        other = spent - sum(used.values())                     # meta, makro, ...: already spent, counted as is
        # lt2: a fixed slot while the backfill runs, a small daily allowance after it; nothing when every job is off
        backfill = store.kv_get(self.con, LT2_FLAG) != "1"
        lt2_cap = 0
        if any(P.on(j) for j in LT2_JOBS):
            lt2_cap = min(LT2_DAY if backfill else LT2_DAILY, max(0, tgt - live_exp - other - REST_MIN))
        # the slot is held back from history and deep_hist / wallets only while the loop reports that its jobs are
        # reading (set_idle, every pass). Nothing reported today, or nothing read for a while: the others get their
        # usual share; the jobs keep their allowance and take it up again when something is due
        lt2_active = store.kv_get(self.con, f"idle:lt2:{day}") == "0"
        lt2_exp = max(used["lt2"], lt2_cap) if lt2_active else used["lt2"]
        hist_cap = 0 if hist_done else min(HIST_NIGHT, max(0, tgt - live_exp - other - lt2_exp - REST_MIN))
        z = datetime.fromtimestamp(now, ZG)
        night_over = z.hour >= 6 and z.date() == _utc_day(now)   # this UTC day's window (01-06 CET) has passed
        hist_exp = used["hist"] if (hist_done or night_over) else max(used["hist"], hist_cap)
        rest = max(0, tgt - live_exp - hist_exp - other - lt2_exp)
        idle = {j: store.kv_get(self.con, f"idle:{j}:{_utc_day(now).isoformat()}") == "1" for j in SHARES}
        caps = split_rest(rest, used, idle)
        # spread over the day: what may be spent by now is the cap times the share of the day gone, plus one hour
        frac = min(1.0, ((now % 86400) + 3600) / 86400)
        out = {"target": tgt, "spent": made, "paused": spent - made, "rest": rest,
               "hist": max(0, hist_cap - used["hist"]),
               "lt2": max(0, (lt2_cap if backfill else int(lt2_cap * frac)) - used["lt2"])}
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
    cap = f" ORDER BY created_ts LIMIT {max(1, LIVE_HOLDERS)}" if hol else ""   # a note costs no call: no cap then
    try:
        due = q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND created_ts > ? AND pool NOT IN "
                f"(SELECT pool FROM holders){noted}{cap}", now - 24 * 3600, now - 6 * 86400)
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

_OWN = {}


def wallet_client(gk):
    """The client the wallet research reads with. 14.12. (owner: "Može"): MemeSonar's own CoinGecko key
    (COINGECKO_API_KEY), not the hackathon key, whose terms keep it to the hackathon project; its calls are then not
    counted in this tracker's calls table (they are not calls of the hackathon key) and the own key's day budget sees
    them through CoinGecko's own usage reading. Without an own key in this process, with a demo key, or with
    LONGTAIL_WALLET_OWN_KEY=0, the tracker's client `gk` as before. One client per key, kept for the process."""
    key = (os.environ.get("COINGECKO_API_KEY") or "").strip()
    if not key or os.environ.get("COINGECKO_DEMO") == "1" or os.environ.get("LONGTAIL_WALLET_OWN_KEY", "1") == "0":
        return gk
    if key == getattr(gk, "key", None) or getattr(gk, "own", ""):
        return gk
    if _OWN.get("key") != key:
        _OWN.update(key=key, gk=G.Gecko(key=key, demo=False))
    return _OWN["gk"]


def wallet_step(con, icon, gk, now=None, max_calls=BATCH, out=None):
    """Top-trader PnL for every candidate token (graduations >= 1.5x, MemeSonar's lists, 24 h movers, pumps), trades
    around midcap pumps, and (every 6 h, no call) the per-wallet aggregate across tokens. Returns calls used.
    8.12.: the top-trader PnL and its aggregate are off unless the switch top_traders is on (longtail/paused.py):
    nothing reads i2_cg_pnl / i2_cg_tok / i2_cg_wallet. A candidate whose turn it is is then noted (in the tracker's
    database, at its usual refresh) and counted as one call not made out of the same max_calls; out["paused"] is how
    many. 23.12. (owner: "Da, prebaci na Helius"): the trades around midcap pumps (i2_trades, which the wallet analysis
    reads) come from Helius (insajderi/chain.py); this read runs only with cg_pump_trades true in longtail/config.json."""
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
    if P.flag("cg_pump_trades") and gk.calls - start + noted < max_calls:   # 23.12.: Helius reads them now
        try:
            evs = wallets.due_events(icon, limit=2)
        except sqlite3.Error:   # no i2_events table (a wallet DB without MemeSonar's event pass)
            evs = []
        for ev in evs:      # on the own key a step ends at max_calls; the event goes on from its next page later
            left = max_calls - (gk.calls - start + noted) if getattr(gk, "own", "") else None
            if left is not None and left <= 0:
                break
            wallets.event_trades(icon, gk, ev["eid"], ev["token"], ev["t0"], max_calls=left)
    if pnl_on and now - float(wallets.kv(icon, "agg_ts", 0)) > 6 * 3600:
        wallets.aggregate(icon, now)
    return gk.calls - start


# ---------- Graduation Survival 2: creator, capture, life, crash, cohort ---------------------------------------------

_OPT = {}


def _opt(name, log=print):
    """A module that may not be there (another lane's step) or must never stop the collector (a new step): the module,
    or None when it cannot be imported. A missing module is silent; any other import error is logged once."""
    if name not in _OPT:
        try:
            _OPT[name] = importlib.import_module(name)
        except ModuleNotFoundError as e:
            _OPT[name] = None
            if e.name != name:
                log(f"lt2: {name} not loaded: {e}")
        except Exception as e:  # noqa: BLE001
            _OPT[name] = None
            log(f"lt2: {name} not loaded: {type(e).__name__}: {e}"[:300])
    return _OPT[name]


class Lt2:
    """The lt2 jobs inside the loop: one turn runs each job that is switched on once, in this order: creator (free
    RPC), capture, life, crash, cohort, creator_gt (the creator job's CoinGecko pass: counted as "creator", switched
    with "creator", with its own wait). Every step runs under its own job name in `calls`, takes at most
    min(BATCH, what is left of the allowance) calls, and is wrapped: a step that raises is logged (once per message)
    and its job waits LT2_COOL_S; a job with nothing to do is asked again after IDLE_S. A turn that already took
    LT2_PASS_S starts no further step (live discovery is next); the following turn starts with the job that was cut,
    so every job gets its turn. capture takes at most LT2_CAPTURE_DAY calls a UTC day."""
    ORDER = ("capture", "life", "crash", "cohort", "creator_gt")
    DAY_CAP = {"capture": LT2_CAPTURE_DAY}    # a busy DEX can cost 20 calls an hour: the rug flag and day candles go on
    IDLE_S = {"creator": 600, "capture": 300, "life": 60, "crash": 300, "sellers": 600, "creator_gt": 600}
    JOB = {"creator_gt": "creator"}           # a step -> its job name in `calls` and its switch (default: the step)

    def __init__(self, con, gk, budget, log=print, rpc=None):
        self.con, self.gk, self.b, self.log = con, gk, budget, log
        self.rpc = rpc            # the creator job's own Solana client (creators.rpc(): never the real-money node)
        self.wait = {}            # job -> not before this time
        self.said = set()
        self.cohort_ready = False
        self.first = 0            # the job of ORDER the next turn starts with (see the time guard in turn)
        self.last_read = time.time()   # the last time an lt2 job read from CoinGecko (idle: see Budget.plan)
        self.sell = None          # the sellers pass in progress (longtail/sellers.Pass), kept between two calls

    def _once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.log(msg)

    def _run(self, job, now, fn):
        """fn() under the job's name. Returns what it returns (calls used); 0 after an error, which is logged and
        makes the job wait. Never raises."""
        prev, self.b.job = self.b.job, self.JOB.get(job, job)
        try:
            return int(fn() or 0)
        except Exception as e:  # noqa: BLE001  one bad answer never stops the loop
            self.wait[job] = now + LT2_COOL_S
            self._once((job, repr(e)[:120]), f"lt2 {job}: {repr(e)[:200]} (the job waits {LT2_COOL_S // 60} min "
                                             "after an error; the same message is not repeated)")
            return 0
        finally:
            self.b.job, self.b.deny = prev, False
            try:
                self.con.commit()
            except sqlite3.Error:
                pass

    def _fn(self, job, now, max_calls):
        """The step of `job` as a function without arguments, or None when its module is not there."""
        con, gk = self.con, self.gk
        if job == "creator":
            mod = _opt("longtail.creators", self.log)
            if mod is None:
                return None

            def go():
                if self.rpc is None:
                    self.rpc = mod.rpc()
                r = mod.step(con, self.rpc, now, max_calls=max_calls)
                if not r["ok"]:
                    raise RuntimeError("the Solana node did not answer")
                if not r["more"]:
                    self.wait["creator"] = now + self.IDLE_S["creator"]   # new graduations: every 10 minutes
                return r["rpc"]
            return go
        if job == "capture":
            mod = _opt("longtail.capture", self.log)
            return None if mod is None else (lambda: mod.step(con, gk, now, max_calls))
        if job == "life":
            mod = _opt("longtail.life", self.log)
            if mod is None:
                return None

            def go():
                if not mod.ready() or (night() and mod.stale(now)):   # the list: once after a start, then once a night
                    mod.refresh(con, now)
                return mod.step(con, gk, now, max_calls)
            return go
        if job == "crash":
            return lambda: deep.crash_step(con, gk, max_calls, now)
        if job == "creator_gt":
            mod = _opt("longtail.creators", self.log)
            if getattr(mod, "gt_step", None) is None:
                return None

            def go():
                r = mod.gt_step(con, gk, now, max_calls, log=self.log)
                if not r["more"]:
                    self.wait["creator_gt"] = now + self.IDLE_S["creator_gt"]   # new graduations: every 10 minutes
                return r["calls"]
            return go
        if job == "cohort":
            mod = _opt("longtail.kohorta", self.log)
            if mod is None:
                return None

            def go():
                if not self.cohort_ready:
                    mod.ensure(con)
                    self.cohort_ready = True
                self.b.deny = max_calls <= 0      # no allowance: its free Solana reads go on, a CoinGecko call does not
                return mod.step(con, gk, self.log, now, max(0, max_calls))
            return go
        return None

    def turn(self, now, allowance):
        """One pass over the jobs. allowance: CoinGecko calls the lt2 slot may still spend now (plan()["lt2"]).
        Returns True when something was read (the loop then comes back after 1 s instead of 5). Never raises."""
        t0, busy, left = time.monotonic(), False, int(allowance or 0)
        if P.on("creator") and now >= self.wait.get("creator", 0):
            fn = self._fn("creator", now, CREATOR_RPC)
            if fn is not None and self._run("creator", now, fn):
                busy = True
        order = self.ORDER[self.first:] + self.ORDER[:self.first]
        self.first, ran = 0, 0
        for job in order:
            if not P.on(self.JOB.get(job, job)) or now < self.wait.get(job, 0) or (left <= 0 and job != "cohort"):
                continue
            if ran and time.monotonic() - t0 > LT2_PASS_S:     # at least one step a turn, then the clock decides
                self.first = self.ORDER.index(job)
                break
            room = min(BATCH, left)
            if job in self.DAY_CAP:
                room = min(room, self.DAY_CAP[job] - self.b.today(job, now))
                if room <= 0:
                    continue
            fn = self._fn(job, now, room)
            if fn is None:
                continue
            n = self._run(job, now, fn)
            ran += 1
            left -= n
            if n:
                busy, self.last_read = True, now
            elif job in self.IDLE_S and now >= self.wait.get(job, 0):
                self.wait[job] = now + self.IDLE_S[job]
        return busy

    def sellers(self, now):
        """The night pass over the stored early trades (longtail/sellers.py), one slice of about sellers.SLICE_S per
        call. Only 01-06 CET (heavy work that must not be cut by a deploy) and only with its switch on; at most one
        finished pass a night, and none when nothing changed. It makes no CoinGecko call: one would be refused before
        it is sent. A pass that the end of the night window cuts is dropped and starts again the next night; a pass
        that fails is dropped, logged once, and the job waits LT2_COOL_S. Returns True when it worked on something.
        Never raises."""
        if not (P.on("sellers") and night()):
            if self.sell is not None:
                self.sell.close()
                self.sell = None
                self.log("lt2 sellers: the night window ended before the pass was finished; it starts again next "
                         "night")
            return False
        if now < self.wait.get("sellers", 0):
            return False
        mod = _opt("longtail.sellers", self.log)
        if mod is None:
            return False

        def go():
            self.b.deny = True
            if self.sell is None:
                if not mod.due(self.con, now):
                    self.wait["sellers"] = now + self.IDLE_S["sellers"]
                    return 0
                self.sell = mod.Pass(self.con, now, self.log)
            try:
                if self.sell.step(mod.SLICE_S):
                    self.sell = None
            except BaseException:
                self.sell.close()
                self.sell = None
                raise
            return 1
        return bool(self._run("sellers", now, go))

    def idle(self, now):
        """True when no lt2 job has read from CoinGecko for LT2_IDLE_S (the plan then gives the slot to the others)."""
        return now - self.last_read > LT2_IDLE_S

    def once(self, job, now, max_calls):
        """run_longtail.py lt2 <job>: one step now, whatever the switch and the waits say. Returns calls used."""
        fn = self._fn(job, now, max_calls)
        if fn is None:
            self.log(f"lt2 {job}: its module is not in this version")
            return 0
        return self._run(job, now, fn)

    def backlog(self, now):
        """{job: items still due (None: not known yet)} for the jobs that are switched on, and whether the cohort
        module is there, switched on and not finished."""
        out = {}
        if P.on("crash"):
            out["crash"] = deep.crash_pending(self.con)
        life = _opt("longtail.life", self.log) if P.on("life") else None
        if life is not None:
            out["life"] = life.pending(self.con)
        capture = _opt("longtail.capture", self.log) if P.on("capture") else None
        if capture is not None:
            out["capture"] = capture.backlog(self.con, now)
        creators = _opt("longtail.creators", self.log) if P.on("creator") else None
        gt = getattr(creators, "gt_pending", None)       # the CoinGecko creator pass, when this version has it
        if gt is not None:
            out["creator"] = gt(self.con, now)
        kohorta = _opt("longtail.kohorta", self.log) if P.on("cohort") else None
        return out, bool(kohorta is not None and not kohorta.done(self.con))

    def flag(self, now):
        """Keep lt2:backfill_done: set when nothing is due any more; taken back when a new large backlog appears
        (more than a day's small allowance, e.g. a pass added by a later version) or the cohort step is not finished.
        Returns the flag's value. With every job switched off nothing is measured, so the flag is left as it is
        (nothing is written or logged: the pass is then the one of before these jobs)."""
        cur = store.kv_get(self.con, LT2_FLAG)
        if not any(P.on(j) for j in LT2_JOBS):
            return cur
        todo, cohort_open = self.backlog(now)
        known = sum(v for v in todo.values() if v)
        if not cohort_open and all(v == 0 for v in todo.values()):
            new = "1"
        elif cur == "1" and (cohort_open or known > LT2_DAILY):
            new = "0"
        else:
            new = cur
        if new != cur:
            store.kv_set(self.con, LT2_FLAG, new)
            self.log(f"lt2: backfill {'done' if new == '1' else 'open again'} (still due: {todo}, cohort open: "
                     f"{cohort_open})")
        return new

    def cache(self, now):
        """The page numbers computed here instead of in the web process, only when longtail/config.json says
        "lt2_in_collector": true and that module has write_cache. Never raises."""
        if not P.flag("lt2_in_collector"):
            return False
        fn = getattr(_opt("longtail.lt2", self.log), "write_cache", None)
        if fn is None:
            return False
        try:
            fn(self.con, now)
            return True
        except Exception as e:  # noqa: BLE001
            self._once(("cache", repr(e)[:120]), f"lt2 cache: {repr(e)[:200]}")
            return False


def lt2_once(what, gk, limit=None, log=print, con=None, now=None):
    """run_longtail.py lt2 <life|crash|creators|capture|sellers|cohort> [--limit N]: one step of one job, once, with
    the loop's own counting (the job's name in `calls`) and stop (STOP_AT, RESERVE). sellers: the whole night pass
    (no CoinGecko call, so no budget check). Returns the calls used, or None when nothing was run."""
    job = {"creators": "creator"}.get(what, what)
    if job == "sellers":
        return _sellers_once(gk, log, con, now)
    if job not in ("life", "crash", "creator", "capture", "cohort"):
        log(f"lt2: unknown step {what!r} (life, crash, creators, capture, sellers, cohort)")
        return None
    con = con or store.connect()
    b = Budget(con, gk)
    b.check()
    if b.stopped():
        log(f"budget: {b.used_now()} calls used (stop at {STOP_AT}, reserve {RESERVE}): nothing run")
        return None
    now = time.time() if now is None else now
    if not P.on(job):
        log(f"lt2 {job}: its switch is off in longtail/config.json; this one step runs anyway")
    lt2 = Lt2(con, gk, b, log)
    if job == "cohort" and _opt("longtail.kohorta", log) is None:
        log("lt2 cohort: longtail/kohorta.py is not in this version")
        return None
    start = gk.calls
    cap = BATCH if limit is None else max(0, int(limit))   # --limit 0 means no CoinGecko call
    n = lt2.once(job, now, cap)
    if job == "creator":     # then its CoinGecko pass, with the same limit in CoinGecko calls
        n += lt2.once("creator_gt", now, cap)
        mod = _opt("longtail.creators", log)
        if getattr(mod, "gt_stopped", None) is not None and mod.gt_stopped(con):
            log("lt2 creator: the GT pass is stopped (an answer had no developer_address; kv creator:gt_stopped)")
    con.commit()
    rpc_calls = getattr(lt2.rpc, "calls", 0)
    log(f"lt2 {job}: CoinGecko calls {gk.calls - start}, Solana RPC calls {rpc_calls}, step returned {n}")
    if job == "capture" and gk.calls == start:
        mod = _opt("longtail.capture", log)
        if mod is not None and not mod.window_safe(now):
            log("lt2 capture: no read starts in the last minutes of a clock hour; run it again after the whole hour")
    return gk.calls - start


def _sellers_once(gk, log, con, now):
    """run_longtail.py lt2 sellers: the whole pass now (it reads only the database; no CoinGecko call is made, and
    one would be refused before it is sent). Returns 0 (calls used), or None when the module is not there."""
    mod = _opt("longtail.sellers", log)
    if mod is None:
        log("lt2 sellers: longtail/sellers.py is not in this version")
        return None
    con = con or store.connect()
    now = time.time() if now is None else now
    if not P.on("sellers"):
        log("lt2 sellers: its switch is off in longtail/config.json; this one pass runs anyway")
    if not night():
        log("lt2 sellers: run by hand outside 01-06 CET; the loop runs it only at night")
    b = Budget(con, gk)
    b.job, b.deny = "sellers", True
    start = gk.calls
    try:
        mod.run(con, now, log)
    finally:
        b.job, b.deny = "live", False
    con.commit()
    log(f"lt2 sellers: CoinGecko calls {gk.calls - start}")
    return 0


# ---------- the loop -------------------------------------------------------------------------------------------------

def run_own(con, gk, lt2, icon, log=print, passes=None):
    """22.12.: the loop on MemeSonar's own key (longtail/vlastiti.py). There is no way back to the old key, so this
    loop replaces the other one for the rest of the process; after a restart the first pass of run() comes here.
    passes: stop after so many (tests)."""
    from longtail import vlastiti
    own, locked, n = None, 0, 0
    while passes is None or n < passes:
        n += 1
        pause = 5
        try:
            if own is None:
                own = vlastiti.Own(con, gk, None, lt2, icon, log)
            pause = own.step()
        except Exception as e:  # noqa: BLE001  a bad answer or a locked file must not stop the collection
            log("own key error:", repr(e)[:300])
        try:
            con.commit()
            locked = 0
        except sqlite3.OperationalError as e:
            if "locked" not in str(e):
                raise
            locked += 1
            if locked == 1:
                log(f"commit: {e}; the open transaction is kept and a later pass commits it")
        if passes is None:
            time.sleep(pause)
    return own


def run(gk, rpc, log=print):
    try:
        os.nice(10)   # a background job: the web app and the money path go first (ops/cpuguard may also pause us)
    except (AttributeError, OSError):
        pass
    con = store.connect()
    b = Budget(con, gk)
    lt2 = Lt2(con, gk, b, log)
    icon = None
    try:
        from insajderi import store as istore
        icon = istore.connect()
        icon.row_factory = sqlite3.Row
    except Exception as e:  # noqa: BLE001  the collector runs without MemeSonar's wallet DB (e.g. a judge's machine)
        log("insajderi.db not available, wallet part off:", e)
    nxt = {}
    locked = 0    # final commits in a row that found the file locked
    # 10.12. (lock, review): connect() tries the switch to WAL once and this process no longer restarts after a locked
    # commit, so a switch that found the file busy (a reader in the web process) is tried again every hour here.
    try:
        journal = con.execute("PRAGMA journal_mode").fetchone()[0]
    except sqlite3.Error:
        journal = "?"

    def due(name, every):
        now = time.time()
        if now >= nxt.get(name, 0):
            nxt[name] = now + every
            return True
        return False

    while True:
        now = time.time()
        pause = 5
        # 22.12.: which key it is may change under a running collector (the date, or CoinGecko refuses the old one)
        kind, _key, why = kljuc.pick(now)
        if kind == kljuc.OWN:
            con.commit()
            return run_own(con, gk, lt2, icon, log)
        if kind == kljuc.NONE and why != "missing":
            if due("no_key", 3600):
                log("key: the hackathon key is over and there is no own key: nothing is read (never the free API)")
            time.sleep(60)
            continue
        try:
            b.check()
            if b.stopped():
                log(f"budget: {b.used_now()} calls used, {b.not_made_month()} not made on purpose (stop at {STOP_AT}, "
                    f"reserve {RESERVE}), collection paused")
                time.sleep(3600)
                continue
            b.job = "live"
            if journal != "wal" and not con.in_transaction and due("wal", 3600):
                journal = store.wal(con)
                if journal == "wal":
                    log("survival.db: journal wal")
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
            if any(P.on(j) for j in LT2_JOBS):   # the lt2 slot is held only while its jobs are reading (Budget.plan)
                b.set_idle("lt2", now, idle=lt2.idle(now))
            plan = b.plan(now, hist_done=done)
            if due("pace_log", 3600):
                log("pace: target {target}, spent {spent}, not made on purpose {paused}, hist {hist}, "
                    "deep_hist {deep_hist}, wallet {wallet}, lt2 {lt2} left now".format(**plan))
                if kljuc._own():     # 22.12.: what the own key would allow today, seen before the change
                    from event_calendar import http as cghttp
                    log(cghttp.cg_tracker_line(now))
            try:   # Graduation Survival 2: before history and before deep_hist / wallets; its failure is its own
                if lt2.turn(now, plan["lt2"]):
                    pause = 1
                if lt2.sellers(now):    # 01-06 CET only, in slices of a few seconds, no CoinGecko call
                    pause = 1
                if due("lt2_flag", 3600):
                    lt2.flag(now)
                if due("lt2_cache", 3600):
                    lt2.cache(now)
            except Exception as e:  # noqa: BLE001
                log("lt2 error:", repr(e)[:300])
            b.job = "live"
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
                pause = 1 if busy else pause
            if icon is not None and plan["wallet"] > 0 and due("wallet", 60):
                b.job = "wallet"
                st = {}
                used = wallet_step(con, icon, wallet_client(gk), now, min(BATCH, plan["wallet"]), out=st)
                b.set_idle("wallet", now, idle=not (used or st.get("paused")))
        except Exception as e:  # noqa: BLE001  a bad answer must not stop a two-week collection
            log("error:", repr(e)[:300])
        b.job = "live"
        # 10.12. (lock): a locked file at this commit no longer ends the process and rolls back the pass's paid reads
        # (39 exits on 9.12.): the transaction stays open and a later pass commits it. One line per locked stretch;
        # any other error still ends the process as before.
        try:
            con.commit()
            if locked:
                log(f"commit: written again after {locked} locked tries")
                locked = 0
        except sqlite3.OperationalError as e:
            if "locked" not in str(e):
                raise
            locked += 1
            if locked == 1:
                log(f"commit: {e}; the open transaction is kept and a later pass commits it")
        time.sleep(pause)
