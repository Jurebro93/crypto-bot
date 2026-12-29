"""The graduation tracker on MemeSonar's own CoinGecko key (22.12.2026): the same numbers from about a tenth of the calls.

Runs inside longtail/jobs.run from the moment longtail/kljuc.py chooses the own key. Its part of that key is hard:
event_calendar/http.CG_TRACKER_DAY requests a day (never more than a third of the day's budget, behind the live jobs),
taken one by one from the day file all jobs share, so the sum of all jobs stays under the month's credit.

What is free (Solana's public node):
  list      every pump.fun graduation, once a minute (longtail/lanac.py); nothing about its later fate matters
  creator   the token's creator from the launchpad's own account (longtail/creators.py)
  buyers    the first buyers (longtail/prvi.py)

What costs a CoinGecko request, in the order of importance ("kind" in own_calls):
  read      once a minute, only when a new graduation waits: its first price, and in the same request (30 pools) the
            re-reads that are due. A request is needed for the new one anyway, so the re-reads cost nothing.
  minute    the first 6 hours in minutes, 1 a graduation (DAY_MAX: not every one on a busy day): the sudden crash, and
            the first price of a late one (those come first, so rugs are a little over-represented on such a day)
  life      day candles of graduations that outlived their week
  hourly    the 7-day hourly path, for a random part of all graduations (sampled(): a hash of the pool address, so
            nobody's result decides who is in). The survival curve does not need it: it uses the readings.
  creator   CoinGecko's "launched by", only where the launchpad's account names no person
The first prices come first (room()): the other kinds share what is left, in that order, and inside a kind the hash
decides, so what is left out on a crowded day is a random part too.
Not possible on this plan, and stopped: older history, the coverage re-reads of the list, holder counts, the full
trades of the first 30 minutes, and new letsbonk / bags graduations (see longtail/lanac.py).

The sample (28.12.2026; longtail/config.json "own_key" uzorak; 1.0: off, every graduation is followed). With 0.10
every graduation is still listed and counted from Solana, but only a random tenth is asked for prices: one whose
rank() is not under the part is written down as 'izvan' (outside) in own_new when it is found, and is never asked for.
rank() is a hash of the address, so nothing that happens later decides who is in, and a token keeps its place for good:
the part in force when it was created counts, also after a change (kv own:uzorak holds the changes; the pages read from
there since when a percentage is that of a sample). Who launched the ones outside is read too, because that is free.
The smaller budget comes only after the sample is live: event_calendar/http.py (CG_TRACKER) has the order and the
reason, and refuses it before that. READS_MIN and NEW_FREE keep it for the readings first: on a small budget the paths
of the full days before the sample wait for weeks and would take every call.
"""
import hashlib
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from event_calendar.http import CG_STRICT_DAY
from longtail import analyze as A
from longtail import collect, creators, deep, kljuc, lanac, life, prvi, store
from longtail import gecko as G
from longtail import kohorta as K
from longtail import paused as P

ZG = ZoneInfo("Europe/Zagreb")
H = 3600
READ_EVERY_S = 60            # one request a minute at most for first prices and re-reads
READS_DAY = 450              # graduations expected a day until the first own day has been counted (measured 22.12.)
LATE_S = 180                 # a first reading later than this is not the graduation price; the minute candles give it
MIN_SOL = 20                 # SOL a real graduation puts into its pool (22.12.: 67-70; the rest of the list 0-3.4)
CADENCE = ((1, 5 * 60), (6, 10 * 60), (24, H), (168, 3 * H))    # re-reads by age (hours) while the token is alive
LAST_H = 168.1               # the last re-read: just past the week
SHARE = 0.6                  # part of the graduations whose hourly path is read (longtail/config.json "own_key")
DAY_MAX = {"minute": 330, "life": 60, "hourly": 220, "creator": 60}
# 28.12.: a request for a new graduation carries up to 29 re-reads. With the sample on few come, and on a small budget the young ones
# would be looked at once in half an hour: a death in the first hour would be seen, and counted, after it. So many requests a day are
# kept for the readings then (one each quarter of an hour), and re-reads alone leave a few for the next new ones.
READS_MIN, NEW_FREE = 96, 3
MINUTE_AGE_S = 6 * H + 600
HOURLY_AGE_S = 169 * H
NEW_TRIES = 60               # about a day of asking for a pool CoinGecko does not know yet
ERR_TRIES, ERR_WAIT_S = 3, H
WALLET_JOB = "valovi"        # the trades around midcap pumps (jobs.wallet_step), now counted as well
WALLET_DAY = CG_STRICT_DAY[WALLET_JOB]

TABLES = """
CREATE TABLE IF NOT EXISTS own_calls (day TEXT, kind TEXT, n INTEGER, PRIMARY KEY (day, kind));
CREATE TABLE IF NOT EXISTS own_state (pool TEXT PRIMARY KEY, created_ts INTEGER, p0 REAL, fdv0 REAL, next_ts INTEGER,
  miss INTEGER, dead_ts INTEGER);
CREATE INDEX IF NOT EXISTS own_state_next ON own_state(next_ts);
"""


def rank(pool):
    """A number from 0 to 1 that depends only on the pool's address."""
    return int(hashlib.sha256(("own:" + pool).encode()).hexdigest()[:8], 16) / 2 ** 32


def share():
    v = kljuc.settings().get("hourly_share")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 else SHARE


def sampled(pool):
    return rank(pool) < share()


def gap_for(age_h):
    return next((g for lim, g in CADENCE if age_h < lim), None)


def next_read(created, now):
    """When a living token is read again; None once its week is over."""
    age = (now - created) / H
    if age >= 168:
        return None
    return int(min(now + gap_for(age), created + LAST_H * H))


def is_dead(p0, fdv0, age_h, price, fdv, vol24):
    """The tracker's death rule (analyze.fate) on one reading."""
    if not p0:
        return False
    return A.fate(p0, [(age_h, A.obs_price(price, fdv, p0, fdv0), vol24)])[0] is not None


class Own:
    def __init__(self, con, gk, rpc=None, lt2=None, icon=None, log=print, now=None):
        now = time.time() if now is None else now
        self.con, self.gk, self.lt2, self.icon, self.log = con, gk, lt2, icon, log
        self.rpc = rpc or K.rpc()
        self.kind, self.job = "read", "live"
        self.nxt, self.err, self.said = {}, {}, {}
        con.executescript(TABLES)
        lanac.ensure(con)
        gk.on_call = self._count
        self.first = prvi.First(con, self.rpc)
        if store.kv_get(con, "own:since") is None:
            store.kv_set(con, "own:since", int(now))
            store.kv_set(con, "own:why", kljuc.pick(now)[2])
            from event_calendar import http as HT
            log(f"key: the tracker reads with MemeSonar's own key from now on ({kljuc.pick(now)[2]}); at most "
                f"{HT.cg_tracker_cap(HT.cg_cap(now))} requests today, new graduations from Solana")
        self.since = int(store.kv_get(con, "own:since"))
        self.parts = json.loads(store.kv_get(con, "own:uzorak") or "[]")      # [[from, part], ...]; [] = always all
        lanac.start(con, now)
        self._seed(now)

    # ---------- counting ----------
    def _count(self, _path):
        day = K._day(time.time())
        self.con.execute("INSERT INTO calls VALUES (?,?,1) ON CONFLICT(day, job) DO UPDATE SET n = n + 1",
                         (day, self.job))
        self.con.execute("INSERT INTO own_calls VALUES (?,?,1) ON CONFLICT(day, kind) DO UPDATE SET n = n + 1",
                         (day, self.kind))

    def used(self, kind, now):
        r = self.con.execute("SELECT n FROM own_calls WHERE day=? AND kind=?", (K._day(now), kind)).fetchone()
        return r[0] if r else 0

    def expected(self, now):
        """Requests the first prices of this UTC day will take: about one a graduation, as many as Solana's list showed
        in the last 24 hours, or shows today so far. With the sample on, only the ones that get a price: about a third of
        the list is dust or a token without the suffix (22.12.: 16 of 50), far more than the followed tenth, and a small
        budget planned for all of them has nothing left for the other reads. And READS_MIN at least."""
        gets = "IN ('wait', 'in', 'late', 'unknown')" if kljuc.uzorak() < 1 else "!= 'izvan'"

        def n(since):
            return self.con.execute("SELECT COUNT(*) FROM own_new WHERE created_ts >= ? AND state " + gets,
                                    (int(since),)).fetchone()[0]
        gone = (now % 86400) / 86400
        a_day = n(now - 86400) if now - self.since >= 86400 else READS_DAY * kljuc.uzorak()
        if gone > 0.1:
            a_day = max(a_day, n(now - now % 86400) / gone)
        return max(1.05 * a_day, READS_MIN if kljuc.uzorak() < 1 else 0)

    def room(self, kind, now):
        """May one more request of this kind be made now? Asked before a read, so that a refusal is never booked
        as a failed read of a token. The reads that can wait get only what the first prices will not need, spread
        over the day; the first prices cannot be made later."""
        from event_calendar import http as HT
        st, cap, ok = HT.cg_tracker_room(now)
        if kind != "read":
            if self.used(kind, now) >= DAY_MAX[kind]:
                return False
            rest = max(0.1 * HT.cg_tracker_cap(cap), HT.cg_tracker_part(st, cap, now) - self.expected(now))
            if sum(self.used(k, now) for k in DAY_MAX) >= HT.allowance(rest, now):
                return False
        return ok

    def _as(self, kind, job):
        self.kind, self.job = kind, job

    def _once(self, key, msg, now, every=H):
        if now >= self.said.get(key, 0):
            self.said[key] = now + every
            self.log(msg)

    def due(self, name, every, now):
        if now >= self.nxt.get(name, 0):
            self.nxt[name] = now + every
            return True
        return False

    # ---------- readings ----------
    def _seed(self, now):
        """The graduations found with the old key whose week is not over go on being read."""
        for r in self.con.execute("SELECT pool, created_ts, price0, fdv0 FROM pools WHERE created_ts > ? AND "
                                  "fdv0 >= 20000 AND fdv0 <= 500000 AND pool NOT IN (SELECT pool FROM own_state)",
                                  (int(now - LAST_H * H),)).fetchall():
            self._track(r["pool"], r["created_ts"], r["price0"], r["fdv0"], now)
        self.con.commit()

    def _track(self, pool, created, p0, fdv0, now):
        """(Re)build a pool's place in the reading schedule from its stored readings."""
        ev = last = None
        o = self.con.execute("SELECT ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? AND age_h IS NOT NULL "
                             "ORDER BY ts", (pool,)).fetchall()
        for ts, age, price, vol, fdv in o:
            last = ts
            if is_dead(p0, fdv0, age, price, fdv, vol):
                ev = ts
                break
        nxt = None if ev else (next_read(created, last) if last else int(now))
        self.con.execute("INSERT OR REPLACE INTO own_state VALUES (?,?,?,?,?,0,?)", (pool, created, p0, fdv0, nxt, ev))

    def reads(self, now):
        """One request for up to 30 pools: the new graduations first, then the re-reads most overdue. Only when a new
        one waits, or when the re-reads alone fill a request or have waited twice their time."""
        con = self.con
        con.execute("UPDATE own_new SET state='small' WHERE state IN ('wait', 'izvan') AND sol < ?", (MIN_SOL,))  # dust
        new = con.execute("SELECT * FROM own_new WHERE state='wait' AND next_ts <= ? ORDER BY created_ts DESC LIMIT 30",
                          (int(now),)).fetchall()
        rows = con.execute("SELECT * FROM own_state WHERE next_ts <= ?", (int(now),)).fetchall()

        def late(r):
            return (now - r["next_ts"]) / (gap_for((r["next_ts"] - r["created_ts"]) / H) or H)
        rows = sorted(rows, key=lambda r: -late(r))
        if not rows and not new:
            return False
        fresh = any(now - r["created_ts"] <= LATE_S or not r["tries"] for r in new)
        if not fresh and (len(rows) < 30 and not (rows and late(rows[0]) >= 1) or not self.spare(now)):
            return False
        rows = rows[:30 - len(new)]
        self._as("read", "live")
        by = {s["pool"]: s for s in map(G.snapshot, self.gk.pools([r["pool"] for r in new] + [r["pool"] for r in rows]))}
        for r in new:
            self._first(r, by.get(r["pool"]), now)
        for r in rows:
            self._again(r, by.get(r["pool"]), now)
        con.commit()
        return True

    def spare(self, now):
        """May a request go to re-reads alone? With the sample on only while a few calls stay free for new graduations."""
        from event_calendar import http as HT
        return kljuc.uzorak() >= 1 or HT.cg_tracker_free(now) >= 1 + NEW_FREE

    def _first(self, r, s, now):
        """The first reading of a new graduation. That it is one is known from Solana (its pool account, and the SOL the
        migration put in), never from what CoinGecko shows today: the liquidity is often missing in the first minute,
        and a pool drained before this reading must be counted, not dropped by its result. A price outside a
        graduation's range, or read late, is not its graduation price: the minute candles give that one ('late').
        (22.12., 30 pools: opened at $22-66k, 4 of them were under $20k a minute later.)"""
        con, sol = self.con, r["sol"]
        # not known yet: the pool, its price, or (when the SOL is not known either) its liquidity: half a minute, then
        # ten, then every half hour
        if s is None or not s["price"] or (sol is None and s["liq"] is None):
            t = r["tries"] + 1
            con.execute("UPDATE own_new SET tries=?, next_ts=?, state=? WHERE pool=?",
                        (t, int(now + (30 if t <= 8 else 600 if t <= 20 else 1800)),
                         "unknown" if t >= NEW_TRIES else "wait", r["pool"]))
            return
        if not collect.is_graduation(s, check_liq=sol is None):
            con.execute("UPDATE own_new SET state='small' WHERE pool=?", (r["pool"],))
            return
        late = now - r["created_ts"] > LATE_S or not s["fdv"] or not A.is_grad(s["fdv"])
        p0, f0 = (None, None) if late else (s["price"], s["fdv"])
        con.execute("INSERT OR IGNORE INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, "
                    "peak, launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (s["pool"], s["token"], s["name"], s["dex"], r["created_ts"], int(now), p0, f0,
                     None if late else s["liq"], s["price"], collect.launchpad_of(s)))
        collect._obs(con, s, now, r["created_ts"])
        con.execute("UPDATE own_new SET state=? WHERE pool=?", ("late" if late else "in", r["pool"]))
        self._track(r["pool"], r["created_ts"], p0, f0, now)

    def _again(self, r, s, now):
        con, pool, age = self.con, r["pool"], (now - r["created_ts"]) / H
        if s is None:
            if not r["miss"]:       # missing from one answer: asked once more before it counts as gone
                con.execute("UPDATE own_state SET miss=1, next_ts=? WHERE pool=?", (int(now + 600), pool))
                return
            con.execute("INSERT OR IGNORE INTO obs (pool, ts, age_h, price, liq, vol_h24, tx_h24) VALUES (?,?,?,0,0,0,0)",
                        (pool, int(now), age))
            con.execute("UPDATE pools SET last_ts=? WHERE pool=?", (int(now), pool))
            dead = age >= 24        # the rule needs a day without trading; before that the silence is only noted
        else:
            collect._obs(con, s, now, r["created_ts"])
            dead = is_dead(r["p0"], r["fdv0"], age, s["price"], s["fdv"], s["vol_h24"])
        con.execute("UPDATE own_state SET miss=0, next_ts=?, dead_ts=? WHERE pool=?",
                    (None if dead else next_read(r["created_ts"], now), int(now) if dead else None, pool))

    # ---------- candles ----------
    def _tried(self, key, now):
        """A read of `key` failed: wait an hour. True once it has failed ERR_TRIES times."""
        n = self.err.get(key, (0, 0))[0] + 1
        self.err[key] = (n, now + ERR_WAIT_S)
        return n >= ERR_TRIES

    def _ready(self, rows, kind, now):
        return sorted((r for r in rows if self.err.get((kind, r["pool"]), (0, 0))[1] <= now),
                      key=lambda r: rank(r["pool"]))

    def minute_due(self, now):
        """The ones without a graduation price first: without it they are in no number at all, and most of them are
        tokens that fell at once. Then the rest, by the hash."""
        return sorted(self._ready(self.con.execute(
            "SELECT pool, created_ts, price0 FROM pools p WHERE created_ts <= ? AND created_ts >= ? AND NOT EXISTS "
            "(SELECT 1 FROM early e WHERE e.pool = p.pool) AND ((fdv0 >= 20000 AND fdv0 <= 500000 AND "
            "first_seen_ts - created_ts < 3600) OR EXISTS (SELECT 1 FROM own_new n WHERE n.pool = p.pool AND "
            "n.state = 'late' AND COALESCE(p.fdv0, 20000) BETWEEN 20000 AND 500000))",
            (int(now - MINUTE_AGE_S), int(now - 14 * 86400))).fetchall(), "minute", now),
            key=lambda r: r["price0"] is not None)

    def minute(self, now, limit=5):
        """The first 6 hours in minutes; a late graduation also gets its graduation price from them."""
        n = 0
        for r in self.minute_due(now)[:limit]:
            if not self.room("minute", now):
                break
            self._as("minute", "live")
            pool, created = r["pool"], r["created_ts"]
            try:
                rows = G.ohlcv(self.gk, pool, "minute", 1, limit=361, before=created + 6 * H + 60)
            except G.NoCredit:
                raise
            except Exception:  # noqa: BLE001
                if not self._tried(("minute", pool), now):
                    raise
                rows = []
            n += 1
            if r["price0"] is None and rows:
                p0 = next((x[4] for x in rows if x[0] >= created and x[4]), None)   # the close of its first full minute
                if not p0 or not A.is_grad(p0 * 1e9):       # it moved out of the range at once: the price it opened at
                    o0 = next((x[1] for x in rows if x[0] > created - 60 and x[1]), None)
                    p0 = o0 if o0 and A.is_grad(o0 * 1e9) else p0
                if p0:
                    self.con.execute("UPDATE pools SET price0=?, fdv0=? WHERE pool=?", (p0, p0 * 1e9, pool))
                    if A.is_grad(p0 * 1e9):
                        self._track(pool, created, p0, p0 * 1e9, now)
                    else:
                        self.con.execute("DELETE FROM own_state WHERE pool=?", (pool,))
            deep.early(self.con, self.gk, pool, rows=rows)
            self.con.commit()
        return n

    def hourly_due(self, now):
        """Every graduation of the days the old key read in full, and the random part of the later ones."""
        whole = self.since - collect.HORIZON_H * H
        return self._ready([r for r in self.con.execute(
            "SELECT pool, created_ts FROM pools p WHERE created_ts <= ? AND created_ts >= ? AND fdv0 >= 20000 AND "
            "fdv0 <= 500000 AND NOT EXISTS (SELECT 1 FROM candles c WHERE c.pool = p.pool)",
            (int(now - HOURLY_AGE_S), int(whole - 3 * 86400))).fetchall()
            if r["created_ts"] <= whole or sampled(r["pool"])], "hourly", now)

    def hourly(self, now, limit=5):
        n = 0
        for r in self.hourly_due(now)[:limit]:
            if not self.room("hourly", now):
                break
            self._as("hourly", "live")
            try:
                rows = G.ohlcv_hour(self.gk, r["pool"], limit=collect.HORIZON_H + 2,
                                    before=r["created_ts"] + (collect.HORIZON_H + 2) * H)
            except G.NoCredit:
                raise
            except Exception:  # noqa: BLE001
                if not self._tried(("hourly", r["pool"]), now):
                    raise
                rows = []
            n += 1
            self.con.executemany("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?)",
                                 [(r["pool"], *c[:6]) for c in rows])
            self.con.execute("INSERT OR IGNORE INTO candles VALUES (?,-1,0,0,0,0,0)", (r["pool"],))
            self.con.commit()
        return n

    def life(self, now):
        if not P.on("life"):
            return 0
        if not life.ready() or (1 <= datetime.fromtimestamp(now, ZG).hour < 6 and life.stale(now)):
            life.refresh(self.con, now)
        if not self.room("life", now):
            return 0
        self._as("life", "life")
        return life.step(self.con, self.gk, now, 1)

    def creators(self, now):
        if not P.on("creator"):
            return 0
        if self.due("curve", 300, now):
            creators.step(self.con, self.rpc, now, max_calls=6)
        if not self.room("creator", now):
            return 0
        self._as("creator", "creator")
        return creators.gt_step(self.con, self.gk, now, 1, log=self.log, no_person=True)["calls"]

    def wallets(self, now):
        """Off since 23.12. (Helius reads them; longtail/config.json cg_pump_trades), then no call is made here.
        The trades around midcap pumps for the wallet research (insajderi.db), as before on the own key but now
        taken from the shared day budget like any other job, and at most WALLET_DAY a day (every request is checked:
        cg_take_strict). A refusal in the middle of an event keeps the pages read (wallets.event_trades)."""
        if self.icon is None:
            return 0
        from event_calendar import http as HT
        from longtail import jobs
        left = WALLET_DAY - (HT._cg_read(now).get("jobs") or {}).get(WALLET_JOB, 0)
        if left <= 0 or not HT.cg_allow(HT._cg_read(now), WALLET_JOB, now)[0]:
            return 0
        if getattr(self, "wgk", None) is None:
            self.wgk = G.Gecko(key=kljuc._own(), demo=False, own=WALLET_JOB)
        return jobs.wallet_step(self.con, self.icon, self.wgk, now, min(20, left))

    # ---------- one pass ----------
    def _try(self, name, now, fn, wait=600):
        """fn(); an error is logged once an hour and that part waits. No room: it waits five minutes."""
        if now < self.nxt.get("wait:" + name, 0):
            return 0
        try:
            return fn(now) or 0
        except G.NoCredit as e:
            self.nxt["wait:" + name] = now + (60 if name == "reads" else 300)
            self._once("room", f"key: no room now ({e}); the reads wait", now)
        except G.NotOnPlan as e:      # asked again tomorrow, not every few minutes
            self.nxt["wait:" + name] = now + 86400
            self._once(name + "plan", f"own key {name}: not in this plan ({e}); asked again in a day", now)
        except Exception as e:  # noqa: BLE001  one bad answer never stops the collector
            self.nxt["wait:" + name] = now + (60 if name in ("reads", "chain") else wait)
            self._once(name + repr(e)[:80], f"own key {name}: {repr(e)[:200]}", now)
        finally:
            try:
                self.con.commit()
            except Exception:  # noqa: BLE001 - jobs.run commits again and says so
                pass
        return 0

    def state(self, m):
        """What a new graduation is written down as, by the part that was in force when it was created."""
        part = next((p for ts, p in reversed(self.parts) if m["created_ts"] >= ts), 1.0)
        return "wait" if rank(m["pool"]) < part else "izvan"

    def chain(self, now):
        part = kljuc.uzorak()
        if part != (self.parts[-1][1] if self.parts else 1.0):
            parts = self.parts + [[int(now), part]]
            store.kv_set(self.con, "own:uzorak", json.dumps(parts))     # first written down: a failed write stops this
            self.parts = parts                                          # pass, so nothing is left out unnoticed
            self.log(f"sample: from now on the price of {part:.0%} of the new graduations is followed, all are counted")
        n = lanac.node(self.rpc)
        ok = lanac.poll(self.con, n, now, self.log) if self.due("poll", READ_EVERY_S, now) else True
        lanac.read(self.con, n, now, self.log, self.state)
        return ok

    def step(self, now=None):
        """One pass of the collector's loop. Returns the seconds to wait before the next one."""
        now = time.time() if now is None else now
        busy = False
        tick = self.due("tick", READ_EVERY_S, now)
        if tick or self.con.execute("SELECT 1 FROM own_sig WHERE next_ts <= ? LIMIT 1", (int(now),)).fetchone():
            self._try("chain", now, self.chain)
        if tick:
            self._try("reads", now, lambda t: self.reads(t) if self.room("read", t) else 0)
        for name, every, fn in (("minute", 60, self.minute), ("life", 120, self.life), ("hourly", 60, self.hourly),
                                ("creators", 120, self.creators), ("wallets", 300, self.wallets)):
            if self.due(name, every, now):
                self._try(name, now, fn)
        if self._try("buyers", now, self.first.slice):
            busy = True
        if self.lt2 is not None and self.lt2.sellers(now):     # 01-06 only, no call (it reads the database)
            busy = True
        if self.due("days", H, now):
            self._try("days", now, lambda t: lanac.days(self.con, t))
            self.log(self.line(now))
        return 1 if busy else 5

    def line(self, now):
        from event_calendar import http as HT
        d = dict(self.con.execute("SELECT kind, n FROM own_calls WHERE day=?", (K._day(now),)).fetchall())
        q = self.con.execute("SELECT COUNT(*) FROM own_sig").fetchone()[0]
        w = self.con.execute("SELECT COUNT(*) FROM own_new WHERE state='wait'").fetchone()[0]
        g, iz = self.con.execute("SELECT COUNT(*), COALESCE(SUM(state = 'izvan'), 0) FROM own_new WHERE created_ts >= ?",
                                 (int(now - 86400),)).fetchone()
        return (HT.cg_tracker_line(now) + "; " + ", ".join(f"{k} {v}" for k, v in sorted(d.items()))
                + f"; migrations in 24 h: {g}" + (f" ({iz} outside the sample)" if iz else "")
                + f", waiting: {q} transactions, {w} first readings, "
                  f"{len(self.minute_due(now))} minute and {len(self.hourly_due(now))} hourly paths")
