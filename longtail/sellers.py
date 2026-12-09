"""Who sold right before a rug, and how often a wallet sells early at all (Graduation Survival 2, the sellers pass).
No CoinGecko call: one pass over the trades of the first 30 minutes that are already stored (early_trades), at night
(01-06 CET), in short slices inside the collector's loop (longtail/jobs.py).

  crash_sellers  win 'crash': for every rug (crash.crash = 1) whose crash minute is 29 or less (only then do the five
                 minutes before the crash and the crash minute itself lie inside the stored 30 minutes), the 10
                 wallets that sold the most in [crash_min - 5, crash_min + 1) minutes after creation, each with at
                 least MIN_USD sold in that window (usd = their sum, n = their sells).
                 win 'dev30': every sell of the token's own creator (an address from `creators`, any source) in the
                 first 30 minutes, as a sum and a count, whatever the amount.
                 src 'early' for both.
  seller_stats   per wallet: pools_sold = tokens it sold at least MIN_USD of in their first 30 minutes, counted only
                 where the window is observable (a rug flag read from candles that says no rug, or a rug with
                 crash_min <= 29); rugs_window = the rugs among them where it sold at least MIN_USD in the window;
                 usd_window = what it sold in those windows; first_ts / last_ts = the creation range of the counted
                 tokens; read_ts = the pass.

Only graduations (deep.GRAD) whose stored trades are complete (snipers.complete = 1: the read reached back to the
creation) take part. A read that stopped at its page cap misses the first minutes, so neither its sellers nor its
creator's sells can be counted.

How the pass keeps the collector going and the memory small:
  * early_trades is read in rowid ranges (RANGE_ROWS / SCAN_ROWS rows a query), so every query holds the read lock
    for a moment only and the collector commits between two of them; no index is added to that table.
  * A pool's trades sit next to each other in rowid order (one insert per read). A first light pass notes the last
    sell rowid of every pool, so the second pass closes a pool exactly when it has seen all of its sells, also if
    some rows were written out of order.
  * The per-wallet sums of the whole pass go to a private temporary SQLite file (deleted when it closes), not to
    memory; at the end they replace the rows of seller_stats in small batches.
  * Idempotent: every pass rebuilds the same rows from the same data (INSERT OR REPLACE; nothing is deleted). kv
    sellers:sig holds what the data looked like at the last pass, so a night with nothing new does nothing, and
    kv sellers:night allows at most one pass a night.
"""
import json
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from longtail import store
from longtail.deep import GRAD

ZG = ZoneInfo("Europe/Zagreb")
EARLY_S = 1800        # the stored trades cover [created, created + 30 min]
MAX_CRASH_MIN = 29    # a rug later than this has its window outside the stored trades
WIN_BEFORE_S = 300    # the window starts 5 minutes before the crash minute ...
WIN_AFTER_S = 60      # ... and ends with the crash minute
MIN_USD = 50.0        # a wallet "sold" in a token or a window when its sells there add up to at least this
TOP = 10              # 'crash' rows per rug
RANGE_ROWS = 200_000  # rowids per query of the light pass (pool -> last sell rowid)
SCAN_ROWS = 50_000    # rowids per query of the main pass
WRITE_ROWS = 5_000    # seller_stats rows per commit
SLICE_S = 2.0         # work per call of Pass.step in the loop
SIG_KEY, NIGHT_KEY, LAST_KEY = "sellers:sig", "sellers:night", "sellers:last"


def night_key(now=None):
    """The night a pass belongs to: the Zagreb date (01-06 CET lies inside one date)."""
    return datetime.fromtimestamp(now if now is not None else time.time(), ZG).date().isoformat()


def signature(con):
    """What the pass reads, in a few cheap numbers: when they are the same as at the last pass, nothing is new."""
    q = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    c = q("SELECT COUNT(*), MAX(read_ts) FROM crash")
    d = q("SELECT COUNT(*), MAX(read_ts) FROM creators WHERE creator != ''")
    s = q("SELECT COUNT(*) FROM snipers WHERE complete = 1")
    t = q("SELECT MAX(rowid) FROM early_trades")
    return ":".join(str(x if x is not None else "") for x in (*c, *d, s[0], t[0]))


def due(con, now=None):
    """True when tonight has no finished pass yet and the data changed since the last one."""
    if store.kv_get(con, NIGHT_KEY) == night_key(now):
        return False
    return store.kv_get(con, SIG_KEY) != signature(con)


def pools(con):
    """{pool: (token, created, observable, window start, window end)} of the graduations whose first 30 minutes of
    trades are stored completely. observable: the rug flag was read from candles and its window lies inside the 30
    minutes (no rug, or a rug at minute 29 or earlier). The window (None, None) unless it is such a rug."""
    out = {}
    for pool, token, created, rug, cmin, n_min in con.execute(
            f"SELECT p.pool, p.token, p.created_ts, c.crash, c.crash_min, c.n_min FROM pools p "
            f"JOIN snipers s ON s.pool = p.pool LEFT JOIN crash c ON c.pool = p.pool "
            f"WHERE s.complete = 1 AND p.created_ts IS NOT NULL AND {GRAD}"):
        lo = hi = None
        obs = bool(n_min) and rug in (0, 1)
        if obs and rug == 1:
            if cmin is not None and cmin <= MAX_CRASH_MIN:
                lo = created + cmin * 60 - WIN_BEFORE_S
                hi = created + cmin * 60 + WIN_AFTER_S
            else:
                obs = False
        out[pool] = (token, int(created), obs, lo, hi)
    return out


def creators_of(con, tokens):
    """{token: {creator, ...}} from every source of `creators` (an address the token's own creator used)."""
    out = {}
    for token, creator in con.execute("SELECT token, creator FROM creators WHERE creator != ''"):
        if token in tokens:
            out.setdefault(token, set()).add(creator)
    return out


class Pass:
    """One rebuild of crash_sellers and seller_stats, done in slices: step() works for about budget_s seconds and
    returns True once everything is written. Between two calls no read lock is held on the database."""

    def __init__(self, con, now=None, log=print):
        self.con, self.log = con, log
        self.now = int(now if now is not None else time.time())
        self.t0 = time.monotonic()
        self.stage = "plan"
        self.info, self.dev, self.last = {}, {}, {}
        self.open = {}            # pool -> {wallet: [usd 30 min, sells 30 min, usd window, sells window]}
        self.cs = []              # crash_sellers rows
        self.pos = 0              # the rowid the current stage has reached
        self.end = 0
        self.sig = None
        self.n = {"pools": 0, "observable": 0, "rugs": 0, "sells": 0, "crash_rows": 0, "dev30_rows": 0,
                  "wallets": 0}
        self.tmp = None           # the private temporary database of the per-wallet sums
        self.cur = None

    # --- the stages ---------------------------------------------------------------------------------------------
    def _plan(self):
        self.sig = signature(self.con)
        self.info = pools(self.con)
        self.dev = creators_of(self.con, {v[0] for v in self.info.values()})
        self.end = self.con.execute("SELECT MAX(rowid) FROM early_trades").fetchone()[0] or 0
        self.tmp = sqlite3.connect("")       # a temporary file of its own, removed when it is closed
        self.tmp.execute("CREATE TABLE acc (wallet TEXT PRIMARY KEY, pools INTEGER, rugs INTEGER, usd REAL, "
                         "first INTEGER, last INTEGER) WITHOUT ROWID")
        self.pos, self.stage = 0, "ranges"

    def _ranges(self, until):
        while self.pos < self.end:
            hi = min(self.end, self.pos + RANGE_ROWS)
            for pool, last in self.con.execute(
                    "SELECT pool, MAX(rowid) FROM early_trades WHERE rowid > ? AND rowid <= ? AND side = 'sell' "
                    "GROUP BY pool", (self.pos, hi)).fetchall():
                if pool in self.info and last > self.last.get(pool, 0):
                    self.last[pool] = last
            self.pos = hi
            if time.monotonic() >= until:
                break
        if self.pos >= self.end:
            self.pos, self.stage = 0, "scan"

    def _scan(self, until):
        info, opn = self.info, self.open
        while self.pos < self.end:
            hi = min(self.end, self.pos + SCAN_ROWS)
            rows = self.con.execute("SELECT pool, wallet, ts, usd FROM early_trades WHERE rowid > ? AND rowid <= ? "
                                    "AND side = 'sell'", (self.pos, hi)).fetchall()
            for pool, w, ts, usd in rows:
                p = info.get(pool)
                if p is None or not w or ts is None:
                    continue
                created = p[1]
                if not created <= ts <= created + EARLY_S:
                    continue
                self.n["sells"] += 1
                usd = float(usd or 0)
                acc = opn.get(pool)
                if acc is None:
                    acc = opn[pool] = {}
                a = acc.get(w)
                if a is None:
                    a = acc[w] = [0.0, 0, 0.0, 0]
                a[0] += usd
                a[1] += 1
                if p[3] is not None and p[3] <= ts < p[4]:
                    a[2] += usd
                    a[3] += 1
            self.pos = hi
            for pool in [q for q in opn if self.last.get(q, 0) <= hi]:
                self._close(pool)
            if time.monotonic() >= until:
                break
        if self.pos >= self.end:
            for pool in list(opn):           # rows of a pool that the light pass did not see (written meanwhile)
                self._close(pool)
            self.cur = self.tmp.execute("SELECT wallet, pools, rugs, usd, first, last FROM acc ORDER BY wallet")
            self.stage = "write"

    def _close(self, pool):
        acc = self.open.pop(pool, None) or {}
        token, created, obs, lo, _hi = self.info[pool]
        self.n["pools"] += 1
        for c in sorted(self.dev.get(token, ())):
            a = acc.get(c)
            if a and a[1]:
                self.cs.append((pool, c, "dev30", round(a[0], 2), a[1], "early"))
                self.n["dev30_rows"] += 1
        if not obs:
            return
        rug = lo is not None
        self.n["observable"] += 1
        self.n["rugs"] += rug
        rows = []
        for w, a in acc.items():
            if a[0] < MIN_USD:
                continue
            win = rug and a[2] >= MIN_USD
            rows.append((w, int(win), round(a[2], 2) if win else 0.0, created, created))
        self.tmp.executemany(
            "INSERT INTO acc VALUES (?, 1, ?, ?, ?, ?) ON CONFLICT(wallet) DO UPDATE SET pools = pools + 1, "
            "rugs = rugs + excluded.rugs, usd = usd + excluded.usd, first = MIN(first, excluded.first), "
            "last = MAX(last, excluded.last)", rows)
        if rug:
            top = sorted(((a[2], w, a[3]) for w, a in acc.items() if a[2] >= MIN_USD), key=lambda x: (-x[0], x[1]))
            for usd, w, n in top[:TOP]:
                self.cs.append((pool, w, "crash", round(usd, 2), n, "early"))
                self.n["crash_rows"] += 1

    def _write(self, until):
        while True:
            batch = self.cur.fetchmany(WRITE_ROWS)
            if not batch:
                break
            self.con.executemany("INSERT OR REPLACE INTO seller_stats (wallet, pools_sold, rugs_window, usd_window, "
                                 "first_ts, last_ts, read_ts) VALUES (?,?,?,?,?,?,?)",
                                 [(w, p, r, round(u, 2), f, la, self.now) for w, p, r, u, f, la in batch])
            self.con.commit()
            self.n["wallets"] += len(batch)
            if time.monotonic() >= until:
                return False
        self.con.executemany("INSERT OR REPLACE INTO crash_sellers (pool, wallet, win, usd, n, src) "
                             "VALUES (?,?,?,?,?,?)", self.cs)
        self.n["seconds"] = round(time.monotonic() - self.t0, 1)
        store.kv_set(self.con, LAST_KEY, json.dumps({"ts": self.now, **self.n}, sort_keys=True))
        store.kv_set(self.con, SIG_KEY, self.sig)
        store.kv_set(self.con, NIGHT_KEY, night_key(self.now))
        self.con.commit()
        self.close()
        self.stage = "done"
        n = self.n
        self.log(f"sellers: {n['pools']} tokens with sells in their first 30 minutes (complete reads), "
                 f"{n['observable']} of them with an observable window ({n['rugs']} rugs), {n['sells']} sells, "
                 f"{n['wallets']} wallets in seller_stats, "
                 f"{n['crash_rows']} crash rows, {n['dev30_rows']} creator rows, {n['seconds']} s")
        return True

    # --- the driver ---------------------------------------------------------------------------------------------
    def step(self, budget_s=SLICE_S):
        """Work for about budget_s seconds; every call moves the pass on by at least one query. True when the pass
        is finished (everything written)."""
        until = time.monotonic() + max(0.0, budget_s)
        if self.stage == "plan":
            self._plan()
        elif self.stage == "ranges":
            self._ranges(until)
        elif self.stage == "scan":
            self._scan(until)
        elif self.stage == "write":
            self._write(until)
        return self.stage == "done"

    def close(self):
        """Drop the temporary file (a pass that is not finished starts again next time)."""
        if self.tmp is not None:
            try:
                self.tmp.close()
            except sqlite3.Error:
                pass
        self.tmp = self.cur = None


def run(con, now=None, log=print, budget_s=60.0):
    """The whole pass at once (run_longtail.py lt2 sellers, tests). Returns the counts it logged."""
    p = Pass(con, now, log)
    try:
        while not p.step(budget_s):
            pass
    finally:
        p.close()
    return p.n


def last(con):
    """The counts of the last finished pass (dict), or None. pools: graduations with complete early trades and at
    least one sell in their first 30 minutes; observable: those of them whose window counts (the denominator of
    pools_sold); rugs: the rugs among those (the denominator of rugs_window); sells, wallets (rows of seller_stats),
    crash_rows, dev30_rows, seconds, ts."""
    try:
        v = store.kv_get(con, LAST_KEY)
        return json.loads(v) if v else None
    except (sqlite3.Error, ValueError):
        return None
